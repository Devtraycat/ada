"""AdaEnv v2: Skill-Conditioned Chibi Spirit-Fox Environment.

Key upgrades from v1 (closing all 4 root causes + 7 audit findings):
1. Fixed analytic [-1, +1] observation scaling (NO RunningMeanStd variance explosion on unseen windows!).
2. Mixed-terrain worker roles (`expressive`, `locomotion`, `multi_ledge`, `toss_recover`) from step 0.
3. 8-skill conditioning (`skill_onehot`) + per-skill residual bounds (zero IDLE/SIT creep!).
4. 4-phase realistic ballistic leap (`crouch 0.20s -> clamped ballistic launch -> cat righting arc -> soft land`).
5. Bounded 2D cat vestibular righting torque (`±1.8 N·m`) when airborne or tumbled.
6. Stateful one-way ledge latching (zero body-wedging, instant unlatch while mouse-grabbed).
7. Action-jerk penalty (`||a_t - 2a_{t-1} + a_{t-2}||^2`) for silky-smooth animations.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

import mujoco
import numpy as np

from ada.motion.cpg import (
    ACTUATED_JOINT_NAMES,
    NUM_SKILLS,
    SKILL_BOUND,
    SKILL_IDLE,
    SKILL_LOAF,
    SKILL_POUNCE,
    SKILL_RECOVER,
    SKILL_RESIDUAL_SCALES,
    SKILL_SIT,
    SKILL_STRETCH,
    SKILL_TROT,
    compute_cpg_pose,
    skill_onehot,
)
from ada.motion.reference import AMP_FRAME_DIM, extract_amp_frame
from ada.sim.world import LedgeSurface, LedgeWorld

DEFAULT_XML_PATH = Path(__file__).resolve().parent.parent / "assets" / "ada.xml"

# Tuned PD gains for compact chibi limbs
BASE_KP = np.array([32.0, 34.0, 28.0, 34.0, 28.0, 38.0, 30.0, 38.0, 30.0, 10.0], dtype=np.float32)
BASE_KD = np.array([2.4,  2.4,  1.9,  2.4,  1.9,  2.6,  2.1,  2.6,  2.1,  0.8], dtype=np.float32)
TORQUE_LIMITS = np.array([24.0, 24.0, 20.0, 24.0, 20.0, 28.0, 24.0, 28.0, 24.0, 9.0], dtype=np.float32)

ACTION_DIM = 11  # 10 residual joint targets + 1 phase cadence modulation

# Realistic agile chibi fox leap envelope (higher shelves use multi-hop + wall-kick parkour in PetBrain!)
MAX_LEAP_DZ = 0.52
MAX_LEAP_DX = 0.85
GRAVITY = 9.81


def _wrap_angle(angle: float) -> float:
    """Wrap continuous hinge angle strictly into [-pi, +pi] (prevents 360-deg spin lock!)."""
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass
class PetCommand:
    """High-level command vector from PetBrain or mixed-terrain training sampler."""

    skill_id: int = SKILL_IDLE
    target_vx: float = 0.0          # world horizontal velocity (-1.25 .. +1.25 m/s)
    drop_through: bool = False      # intentionally drop down through current one-way ledge
    pounce_trigger: bool = False    # request 4-phase ballistic pounce toward (goal_x, goal_z)
    pounce_target_x: float = 0.0
    pounce_target_z: float = 0.25
    wall_kick_armed: bool = False   # arm crisp parkour wall-kick off vertical UI divider / window edge
    wall_kick_wall_x: float = 0.0
    wall_kick_target_x: float = 0.0
    wall_kick_target_z: float = 0.50
    view_yaw_target: float = 1.0    # continuous 2.5D yaw target (-1 left, 0 front, +1 right)
    head_tilt: float = 0.0          # cute curious head tilt (-0.22 .. +0.22 rad)
    stretch_progress: float = 0.0
    wide_brace: bool = False        # brace stance during WINDOW_SURF
    pet_happy: bool = False         # faster happy tail wag while petted
    goal_x: float = 0.0
    goal_z: float = 0.15
    look_x: float = 0.5
    look_z: float = 0.25


class AdaEnv:
    """Fast MuJoCo environment for chibi spirit-fox Ada v2."""

    def __init__(
        self,
        xml_path: str | Path = DEFAULT_XML_PATH,
        worker_role: str = "multi_ledge",
        domain_rand: bool = True,
        max_steps: int = 360,
        seed: int | None = None,
    ) -> None:
        self.xml_path = Path(xml_path)
        self.model = mujoco.MjModel.from_xml_path(str(self.xml_path))
        self.data = mujoco.MjData(self.model)
        self.world = LedgeWorld(self.model)

        self.substeps = 8  # 240 Hz / 8 = 30 Hz policy
        self.dt = float(self.model.opt.timestep) * self.substeps
        self.worker_role = worker_role
        self.domain_rand = domain_rand
        self.max_steps = max_steps
        self.rng = np.random.default_rng(seed)

        # Cache joint, site, and body IDs
        self.act_jnt_ids = np.array(
            [mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, n) for n in ACTUATED_JOINT_NAMES],
            dtype=np.int32,
        )
        self.act_qpos_idx = self.model.jnt_qposadr[self.act_jnt_ids].astype(np.int32)
        self.act_qvel_idx = self.model.jnt_dofadr[self.act_jnt_ids].astype(np.int32)
        self.act_low = self.model.jnt_range[self.act_jnt_ids, 0].astype(np.float32)
        self.act_high = self.model.jnt_range[self.act_jnt_ids, 1].astype(np.float32)

        self.neck_jnt = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "neck")
        self.neck_qpos = int(self.model.jnt_qposadr[self.neck_jnt])
        self.neck_qvel = int(self.model.jnt_dofadr[self.neck_jnt])

        self.root_qpos_idx = (
            int(self.model.jnt_qposadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_x")]),
            int(self.model.jnt_qposadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_z")]),
            int(self.model.jnt_qposadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_yaw")]),
            int(self.model.jnt_qposadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_pitch")]),
        )
        self.root_qvel_idx = (
            int(self.model.jnt_dofadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_x")]),
            int(self.model.jnt_dofadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_z")]),
            int(self.model.jnt_dofadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_yaw")]),
            int(self.model.jnt_dofadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, "root_pitch")]),
        )

        self.site_ids = {
            "paw_fl": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "paw_fl_site"),
            "paw_fr": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "paw_fr_site"),
            "paw_bl": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "paw_bl_site"),
            "paw_br": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "paw_br_site"),
            "head": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "head_site"),
            "chest": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "chest_site"),
            "pelvis": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "pelvis_site"),
            "tail_tip": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, "tail_tip_site"),
        }

        self.mouse_eq_id = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_EQUALITY, "mouse_grab_eq")
        self.mouse_mocap_id = int(
            self.model.body_mocapid[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_BODY, "mouse_anchor")]
        )

        self._nom_body_mass = self.model.body_mass.copy()
        self._nom_geom_friction = self.model.geom_friction.copy()
        self._kp = BASE_KP.copy()
        self._kd = BASE_KD.copy()
        self._torque_scale = np.ones(10, dtype=np.float32)

        # Episode / runtime state
        self.step_count = 0
        self.sim_time = 0.0
        self.gait_phase = 0.0
        self.facing: float = 1.0
        self.prev_action = np.zeros(ACTION_DIM, dtype=np.float32)
        self.prev2_action = np.zeros(ACTION_DIM, dtype=np.float32)
        self.smooth_action = np.zeros(ACTION_DIM, dtype=np.float32)
        self.obs_noise_std = 0.0
        self.command = PetCommand()
        self.is_grabbed = False
        self.air_time = 0.0
        self.was_grounded = True
        self.last_land_impact = 0.0
        self.clamber_timer = 0
        self.clamber_target: tuple[float, float] | None = None
        self.wall_kick_timer = 0
        self.wall_kick_cooldown = 0
        self.wall_kick_side = 0.0
        self._wall_kick_dest: tuple[float, float] | None = None
        self._wall_kick_x = 0.0

        # 4-phase pounce state machine inside env (ensures clean crouch -> launch -> arc -> absorb)
        # 0=idle, 1=crouch_aim (6 steps=0.20s), 2=air_arc, 3=land_absorb (5 steps=0.16s)
        self.pounce_stage = 0
        self._pounce_timer = 0
        self._pounce_cooldown = 0
        self._pounce_target = (0.0, 0.35)
        self._pounce_wall_kick: tuple[float, float, float] | None = None

        self._cmd_timer = 0
        self._push_timer = 0
        self.last_amp_frame = np.zeros(AMP_FRAME_DIM, dtype=np.float32)

        self.obs_dim = int(self._get_obs().shape[0])
        self.action_dim = ACTION_DIM

    def set_facing(self, new_facing: float) -> None:
        f = 1.0 if new_facing >= 0.0 else -1.0
        if f != self.facing:
            self.facing = f
            self.data.qpos[self.root_qpos_idx[2]] = 0.0 if f > 0.0 else math.pi
            self.data.qvel[self.root_qvel_idx[2]] = 0.0

    def _lock_planar_yaw(self) -> None:
        self.data.qpos[self.root_qpos_idx[2]] = 0.0 if self.facing > 0.0 else math.pi
        self.data.qvel[self.root_qvel_idx[2]] = 0.0

    def _min_paw_z(self) -> float:
        return min(
            float(self.data.site_xpos[self.site_ids[k]][2])
            for k in ("paw_fl", "paw_fr", "paw_bl", "paw_br")
        )

    def _min_all_body_z(self) -> float:
        """Lowest point across ALL collision parts (paws, pelvis, chest, head) — prevents mid-body ledge wedging!"""
        paw_min = self._min_paw_z() - 0.014
        pelvis_bot = float(self.data.site_xpos[self.site_ids["pelvis"]][2]) - 0.048
        chest_bot = float(self.data.site_xpos[self.site_ids["chest"]][2]) - 0.048
        head_bot = float(self.data.site_xpos[self.site_ids["head"]][2]) - 0.056
        return min(paw_min, pelvis_bot, chest_bot, head_bot)

    def _apply_domain_randomization(self) -> None:
        self.model.body_mass[:] = self._nom_body_mass
        self.model.geom_friction[:] = self._nom_geom_friction
        self._kp = BASE_KP.copy()
        self._kd = BASE_KD.copy()
        self._torque_scale = np.ones(10, dtype=np.float32)
        self.obs_noise_std = 0.0

        if not self.domain_rand:
            return

        mass_scale = float(self.rng.uniform(0.88, 1.12))
        mask = self._nom_body_mass < 50.0
        self.model.body_mass[mask] = self._nom_body_mass[mask] * mass_scale
        self.model.geom_friction[:, 0] = self._nom_geom_friction[:, 0] * float(self.rng.uniform(0.75, 1.25))
        self._kp = BASE_KP * self.rng.uniform(0.86, 1.14, size=10).astype(np.float32)
        self._kd = BASE_KD * self.rng.uniform(0.86, 1.14, size=10).astype(np.float32)
        self._torque_scale = self.rng.uniform(0.88, 1.12, size=10).astype(np.float32)
        self.obs_noise_std = 0.008

    def _sample_command(self) -> None:
        """Role-aware command sampler covering ALL 8 skills cleanly."""
        px = float(self.data.qpos[self.root_qpos_idx[0]])
        pz = float(self.data.qpos[self.root_qpos_idx[1]])
        role = self.worker_role
        r = float(self.rng.random())

        skill = SKILL_IDLE
        cmd_vx = 0.0
        drop = False
        pounce = False
        ptx, ptz = px, pz
        gx, gz = px, pz
        stretch_p = 0.0

        if role == "expressive":
            if r < 0.28:
                skill = SKILL_IDLE
            elif r < 0.58:
                skill = SKILL_SIT
            elif r < 0.80:
                skill = SKILL_LOAF
            else:
                skill = SKILL_STRETCH
                stretch_p = 0.0
            gx = px + float(self.rng.uniform(-0.5, 0.5))
            gz = pz + float(self.rng.uniform(-0.05, 0.25))
            self._cmd_timer = int(self.rng.integers(45, 95))

        elif role == "locomotion":
            if r < 0.14:
                skill = SKILL_IDLE
                cmd_vx = 0.0
            elif r < 0.68:
                skill = SKILL_TROT
                d = -1.0 if self.rng.random() < 0.5 else 1.0
                cmd_vx = d * float(self.rng.uniform(0.35, 0.75))
                gx = px + d * float(self.rng.uniform(0.8, 1.8))
            else:
                skill = SKILL_BOUND
                d = -1.0 if self.rng.random() < 0.5 else 1.0
                cmd_vx = d * float(self.rng.uniform(0.85, 1.25))
                gx = px + d * float(self.rng.uniform(1.2, 2.2))
            gz = self.world.highest_surface_under(gx, pz + 0.4) + 0.146
            self._cmd_timer = int(self.rng.integers(60, 120))

        elif role == "toss_recover":
            skill = SKILL_RECOVER if r < 0.55 else (SKILL_TROT if r < 0.85 else SKILL_SIT)
            if skill == SKILL_TROT:
                d = -1.0 if self.rng.random() < 0.5 else 1.0
                cmd_vx = d * float(self.rng.uniform(0.40, 0.70))
                gx = px + d * 1.0
            self._cmd_timer = int(self.rng.integers(50, 95))

        else:
            # multi_ledge: Realistic Dock -> window toolbar -> window top hops & drops
            above = [
                l for l in self.world.ledges
                if 0.08 < (l.z_top - (pz - 0.14)) <= MAX_LEAP_DZ and abs(l.cx - px) <= 1.2
            ]
            if above and r < 0.48:
                l = above[int(self.rng.integers(0, len(above)))]
                tx = float(np.clip(px + self.rng.uniform(-0.4, 0.4), l.x_min + 0.10, l.x_max - 0.10))
                skill = SKILL_POUNCE
                pounce = True
                ptx, ptz = tx, l.z_top
                gx, gz = tx, l.z_top + 0.146
                cmd_vx = float(np.clip((tx - px) * 1.1, -0.75, 0.75))
            elif pz > 0.25 and r < 0.65:
                skill = SKILL_TROT
                d = -1.0 if self.rng.random() < 0.5 else 1.0
                cmd_vx = d * float(self.rng.uniform(0.35, 0.70))
                drop = True
                gx, gz = px + d * 0.6, 0.15
            elif r < 0.85:
                skill = SKILL_TROT
                d = -1.0 if self.rng.random() < 0.5 else 1.0
                cmd_vx = d * float(self.rng.uniform(0.40, 0.75))
                gx = px + d * 1.2
                gz = pz
            else:
                skill = SKILL_SIT
                cmd_vx = 0.0
            self._cmd_timer = int(self.rng.integers(55, 110))

        self.command = PetCommand(
            skill_id=skill,
            target_vx=cmd_vx,
            drop_through=drop,
            pounce_trigger=pounce,
            pounce_target_x=ptx,
            pounce_target_z=ptz,
            stretch_progress=stretch_p,
            goal_x=gx,
            goal_z=gz,
            look_x=gx,
            look_z=gz + 0.12,
        )
        if abs(cmd_vx) > 0.12:
            self.set_facing(1.0 if cmd_vx > 0 else -1.0)

    def reset(
        self,
        ledges: list[LedgeSurface] | None = None,
        command: PetCommand | None = None,
        toss_start: bool | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        mujoco.mj_resetData(self.model, self.data)
        self._apply_domain_randomization()
        self.world.reset_latches()

        self.step_count = 0
        self.sim_time = 0.0
        self.gait_phase = float(self.rng.uniform(0.0, 2.0 * math.pi))
        self.facing = 1.0 if self.rng.random() < 0.5 else -1.0
        self.prev_action.fill(0.0)
        self.prev2_action.fill(0.0)
        self.smooth_action.fill(0.0)
        self.is_grabbed = False
        self.air_time = 0.0
        self.was_grounded = True
        self.last_land_impact = 0.0
        self.clamber_timer = 0
        self.clamber_target = None
        self.wall_kick_timer = 0
        self.wall_kick_cooldown = 0
        self.wall_kick_side = 0.0
        self._wall_kick_dest = None
        self.pounce_stage = 0
        self._pounce_timer = 0
        self._pounce_cooldown = 0
        self._pounce_wall_kick = None
        self.data.eq_active[self.mouse_eq_id] = 0

        layout = self.world.sample_role_layout(self.worker_role, self.rng) if ledges is None else ledges
        self.world.set_ledges(layout, self.data, force_solid=True)

        spawn_x = float(self.rng.uniform(-0.4, 0.4)) if ledges is None else 0.0
        surf_z = self.world.highest_surface_under(spawn_x, 3.0)

        if toss_start is None:
            is_toss = (self.worker_role == "toss_recover" and self.rng.random() < 0.72) or (self.rng.random() < 0.08)
        else:
            is_toss = toss_start

        self.data.qpos[self.root_qpos_idx[0]] = spawn_x
        self.data.qpos[self.root_qpos_idx[2]] = 0.0 if self.facing > 0 else math.pi

        if is_toss:
            # Realistic tossed / upside-down drop recovery training!
            self.data.qpos[self.root_qpos_idx[1]] = surf_z + float(self.rng.uniform(0.26, 0.65))
            self.data.qpos[self.root_qpos_idx[3]] = float(self.rng.uniform(-math.pi, math.pi))
            self.data.qpos[self.act_qpos_idx] = compute_cpg_pose(SKILL_RECOVER, 0.0, 0.0, 0.0)
            self.data.qvel[self.root_qvel_idx[0]] = float(self.rng.uniform(-1.1, 1.1))
            self.data.qvel[self.root_qvel_idx[1]] = float(self.rng.uniform(-0.5, 0.8))
            self.data.qvel[self.root_qvel_idx[3]] = float(self.rng.uniform(-3.0, 3.0))
        else:
            self.data.qpos[self.root_qpos_idx[1]] = surf_z + 0.146
            self.data.qpos[self.root_qpos_idx[3]] = float(self.rng.uniform(-0.03, 0.03))
            self.data.qpos[self.act_qpos_idx] = compute_cpg_pose(SKILL_IDLE, 0.0, 0.0, 0.0)

        mujoco.mj_forward(self.model, self.data)
        self.world.reset_latches()
        self.world.set_ledges(
            layout,
            self.data,
            body_x=spawn_x,
            min_all_z=self._min_all_body_z(),
            min_paw_z=self._min_paw_z(),
            body_vz=0.0,
        )
        mujoco.mj_forward(self.model, self.data)

        if command is not None:
            self.command = command
            self._cmd_timer = 999999
        else:
            self._sample_command()

        self._push_timer = int(self.rng.integers(60, 150))
        self.last_amp_frame = self._get_amp_frame()
        return self._get_obs(), {"amp_frame": self.last_amp_frame.copy()}

    def set_mouse_grab(self, active: bool, world_x: float = 0.0, world_z: float = 0.4) -> None:
        self.is_grabbed = active
        self.data.eq_active[self.mouse_eq_id] = 1 if active else 0
        if active:
            self.data.mocap_pos[self.mouse_mocap_id] = np.array([world_x, 0.0, world_z], dtype=np.float64)
            self.pounce_stage = 0

    def apply_poke_impulse(self, fx: float, fz: float) -> None:
        self.data.qvel[self.root_qvel_idx[0]] += float(np.clip(fx, -2.0, 2.0))
        self.data.qvel[self.root_qvel_idx[1]] += float(np.clip(fz, -0.8, 2.0))

    def _compute_ballistic_launch(
        self, px: float, pz: float, tx: float, tz: float, max_dz: float = MAX_LEAP_DZ, max_dx: float = MAX_LEAP_DX
    ) -> tuple[float, float]:
        """Compute realistic, strictly clamped cat-fox launch velocities (vx, vz) to land on (tx, tz)."""
        raw_dz = tz - (pz - 0.145)
        dz = float(np.clip(raw_dz, -0.15, max_dz))
        dx = float(np.clip(tx - px, -max_dx, max_dx))
        # Clear target ledge top by +0.16m (or +0.14m for horizontal gap-hops) so entire body clears cleanly!
        clearance = 0.16 if dz >= 0.02 else 0.14
        apex_dz = max(0.14, dz + clearance)
        vz = float(np.clip(math.sqrt(2.0 * GRAVITY * apex_dz), 1.85, 3.65))
        t_up = vz / GRAVITY
        drop_h = max(0.06, apex_dz - dz)
        t_down = math.sqrt(2.0 * drop_h / GRAVITY)
        t_flight = max(0.24, t_up + t_down)
        vx = float(np.clip(dx / t_flight, -1.85, 1.85))
        return vx, vz

    def _compute_neck_torque(self) -> float:
        head_pos = self.data.site_xpos[self.site_ids["head"]]
        dx_local = (self.command.look_x - float(head_pos[0])) * self.facing
        dz = self.command.look_z - float(head_pos[2])
        desired_world_pitch = -math.atan2(dz, max(0.14, abs(dx_local) + 0.12))
        body_pitch = float(self.data.qpos[self.root_qpos_idx[3]]) + float(self.data.qpos[self.act_qpos_idx[0]])
        target_neck = float(np.clip(desired_world_pitch - body_pitch, -0.72, 0.68))
        q = float(self.data.qpos[self.neck_qpos])
        qd = float(self.data.qvel[self.neck_qvel])
        return float(np.clip(12.0 * (target_neck - q) - 1.1 * qd, -8.0, 8.0))

    def _get_amp_frame(self) -> np.ndarray:
        px = float(self.data.qpos[self.root_qpos_idx[0]])
        pz = float(self.data.qpos[self.root_qpos_idx[1]])
        surf_z = self.world.highest_surface_under(px, pz + 0.05)
        return extract_amp_frame(
            self.model, self.data, self.act_qpos_idx, self.act_qvel_idx,
            self.root_qpos_idx, self.root_qvel_idx, self.site_ids, surf_z, self.facing
        )

    def _get_obs(self) -> np.ndarray:
        """Analytically fixed-scale [-1, +1] 78-D observation (NO RunningMeanStd needed!)."""
        f = self.facing
        rx_i, rz_i, _ry_i, rp_i = self.root_qpos_idx
        rvx_i, rvz_i, _rvy_i, rvp_i = self.root_qvel_idx

        px = float(self.data.qpos[rx_i])
        pz = float(self.data.qpos[rz_i])
        pitch = float(self.data.qpos[rp_i])
        vx_local = float(self.data.qvel[rvx_i]) * f
        vz = float(self.data.qvel[rvz_i])
        vpitch = float(self.data.qvel[rvp_i])

        surf_z = self.world.highest_surface_under(px, pz + 0.05)
        h_above = float(np.clip((pz - surf_z) / 0.35, -0.5, 2.0))

        q_act = np.clip(self.data.qpos[self.act_qpos_idx].astype(np.float32) / 1.6, -1.5, 1.5)
        qd_act = np.clip(self.data.qvel[self.act_qvel_idx].astype(np.float32) / 10.0, -1.5, 1.5)
        contacts = (self.data.sensordata[:5] > 0.05).astype(np.float32)
        down_scan, up_scan, corners = self.world.compute_terrain_sensors(px, self._min_paw_z(), f)

        goal_dx = float(np.clip((self.command.goal_x - px) * f / 2.0, -1.0, 1.0))
        goal_dz = float(np.clip((self.command.goal_z - pz) / 1.0, -1.0, 1.0))

        # 8 (root+phase) + 10 (q) + 10 (qd) + 11 (prev_act) + 5 (contacts) + 19 (terrain)
        # + 8 (skill_onehot) + 7 (cmd+pounce) = 78 dims, ALL naturally scaled in [-1, 1]!
        obs = np.concatenate(
            [
                np.array(
                    [
                        h_above,
                        math.cos(pitch),
                        math.sin(pitch),
                        float(np.clip(vx_local / 1.5, -1.5, 1.5)),
                        float(np.clip(vz / 3.0, -1.5, 1.5)),
                        float(np.clip(vpitch / 6.0, -1.5, 1.5)),
                        math.sin(self.gait_phase),
                        math.cos(self.gait_phase),
                    ],
                    dtype=np.float32,
                ),
                q_act,
                qd_act,
                self.prev_action,
                contacts,
                down_scan,
                up_scan,
                corners,
                skill_onehot(self.command.skill_id),
                np.array(
                    [
                        float(np.clip(self.command.target_vx * f / 1.5, -1.0, 1.0)),
                        float(self.pounce_stage) / 3.0,
                        1.0 if self.command.drop_through else 0.0,
                        goal_dx,
                        goal_dz,
                        1.0 if self.is_grabbed else 0.0,
                        float(np.clip(self.air_time / 0.6, 0.0, 1.0)),
                    ],
                    dtype=np.float32,
                ),
            ]
        )

        if self.obs_noise_std > 0.0:
            obs = obs + self.rng.normal(0.0, self.obs_noise_std, size=obs.shape).astype(np.float32)
        return obs.astype(np.float32)

    def step(
        self,
        action: np.ndarray,
        live_mode: bool = False,
    ) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        prev_amp = self.last_amp_frame.copy()

        raw_act = np.clip(np.asarray(action, dtype=np.float32), -1.0, 1.0)
        self.smooth_action = 0.35 * self.smooth_action + 0.65 * raw_act

        # Update facing cleanly when moving or aiming a pounce
        if self.command.pounce_trigger and abs(self.command.pounce_target_x - float(self.data.qpos[self.root_qpos_idx[0]])) > 0.08:
            self.set_facing(1.0 if self.command.pounce_target_x >= float(self.data.qpos[self.root_qpos_idx[0]]) else -1.0)
        elif abs(self.command.target_vx) > 0.10:
            self.set_facing(1.0 if self.command.target_vx > 0 else -1.0)

        # Wrap continuous root_pitch into [-pi, +pi] so 360-deg flips NEVER lock RECOVER_LAND!
        self.data.qpos[self.root_qpos_idx[3]] = _wrap_angle(float(self.data.qpos[self.root_qpos_idx[3]]))

        px_now = float(self.data.qpos[self.root_qpos_idx[0]])
        pz_now = float(self.data.qpos[self.root_qpos_idx[1]])
        pitch_now = float(self.data.qpos[self.root_qpos_idx[3]])
        vz_now_pre = float(self.data.qvel[self.root_qvel_idx[1]])
        min_paw_pre = self._min_paw_z()
        surf_now = self.world.highest_surface_under(px_now, min_paw_pre + 0.035)
        contacts_now = self.data.sensordata[:4] > 0.05
        near_surf = (0.0 <= (min_paw_pre - surf_now) < 0.032) and (vz_now_pre <= 0.35)
        grounded = bool(np.any(contacts_now) or near_surf)
        tumbled = abs(pitch_now) > 1.00

        if grounded or self.is_grabbed:
            if not self.was_grounded and grounded and not self.is_grabbed:
                self.last_land_impact = float(np.clip(-float(self.data.qvel[self.root_qvel_idx[1]]) / 3.0, 0.0, 1.0))
            else:
                self.last_land_impact = max(0.0, self.last_land_impact - 0.16)
            self.air_time = 0.0
        else:
            self.air_time += self.dt
            self.last_land_impact = 0.0
        self.was_grounded = grounded

        # Agile Fox-Kitten Parkour: WALL_KICK (wall-plant + diagonal kick-off vertical UI walls!)
        if self.wall_kick_cooldown > 0:
            self.wall_kick_cooldown -= 1

        if live_mode and not self.is_grabbed and not self.command.drop_through:
            if self.wall_kick_timer > 0:
                self.wall_kick_timer -= 1
                kick_dir = -self.wall_kick_side  # push away from the wall
                self.set_facing(kick_dir)
                if self.wall_kick_timer > 0:
                    # Brief agile 2-tick paw plant against vertical wall
                    self.data.qvel[self.root_qvel_idx[0]] = 0.0
                    self.data.qvel[self.root_qvel_idx[1]] = max(-0.10, float(self.data.qvel[self.root_qvel_idx[1]]) * 0.25)
                    self.data.qvel[self.root_qvel_idx[3]] *= 0.4
                else:
                    # Crisp diagonal parkour kick-off!
                    if self._wall_kick_dest is not None:
                        dx_t, dz_t = self._wall_kick_dest
                        kvx, kvz = self._compute_ballistic_launch(px_now, pz_now, dx_t, dz_t, max_dz=0.66, max_dx=0.95)
                        # Ensure strong push away from wall so we don't stall on it
                        if abs(kvx) < 0.55:
                            kvx = kick_dir * 0.72
                    else:
                        kvx, kvz = kick_dir * 1.10, 2.75
                    self.data.qvel[self.root_qvel_idx[0]] = kvx
                    self.data.qvel[self.root_qvel_idx[1]] = kvz
                    self.data.qvel[self.root_qvel_idx[3]] = -0.40
                    self.pounce_stage = 2
                    self._pounce_timer = 4
                    self.wall_kick_cooldown = 10
                    self._wall_kick_dest = None
            elif not grounded and self.air_time > 0.04 and self.wall_kick_cooldown == 0 and abs(pitch_now) < 1.10:
                # Check latched/armed parkour wall first, then opportunistic nearby vertical UI divider while climbing
                hit_wall_x: float | None = None
                hit_dest: tuple[float, float] | None = None
                if self._pounce_wall_kick is not None:
                    wx, dtx, dtz = self._pounce_wall_kick
                    if abs(px_now - wx) <= 0.16:
                        hit_wall_x = wx
                        hit_dest = (dtx, dtz)
                        self._pounce_wall_kick = None
                elif self.command.wall_kick_armed and abs(px_now - self.command.wall_kick_wall_x) <= 0.16:
                    hit_wall_x = self.command.wall_kick_wall_x
                    hit_dest = (self.command.wall_kick_target_x, self.command.wall_kick_target_z)
                    self.command.wall_kick_armed = False
                elif self.command.goal_z > pz_now + 0.14:
                    for w in self.world.walls:
                        if w.active and abs(px_now - w.x) <= 0.11 and (w.z_min - 0.04 <= pz_now <= w.z_max + 0.04):
                            # Moving toward wall
                            if float(self.data.qvel[self.root_qvel_idx[0]]) * (w.x - px_now) > -0.15:
                                hit_wall_x = w.x
                                hit_dest = (self.command.goal_x, max(pz_now + 0.25, self.command.goal_z))
                                break
                if hit_wall_x is not None:
                    self.wall_kick_side = 1.0 if hit_wall_x >= px_now else -1.0
                    self._wall_kick_x = hit_wall_x
                    self._wall_kick_dest = hit_dest
                    self.wall_kick_timer = 3  # 0.10s paw-plant -> crisp diagonal launch!
                    self.set_facing(-self.wall_kick_side)

        # Agile Kitten LEDGE_CLAMBER (catch UI edge & vault up smoothly if a jump clips the corner!)
        if live_mode and not self.is_grabbed and not self.command.drop_through and self.wall_kick_timer == 0:
            if self.clamber_timer > 0 and self.clamber_target is not None:
                tx, tz = self.clamber_target
                self.clamber_timer -= 1
                self.data.qvel[self.root_qvel_idx[0]] = float(np.clip((tx - px_now) * 4.5, -1.3, 1.3))
                self.data.qvel[self.root_qvel_idx[1]] = float(np.clip((tz - pz_now) * 6.8, 0.45, 2.5))
                self.data.qvel[self.root_qvel_idx[3]] *= 0.60
                if self.clamber_timer == 0 or pz_now >= tz - 0.02:
                    self.clamber_timer = 0
                    self.clamber_target = None
            elif not grounded and self.air_time > 0.12 and float(self.data.qvel[self.root_qvel_idx[1]]) < 0.55 and abs(pitch_now) < 0.90:
                chest_z = float(self.data.site_xpos[self.site_ids["chest"]][2])
                for l in self.world.ledges:
                    if not l.active:
                        continue
                    near_left = abs(px_now - l.x_min) < 0.13 and self.facing > 0
                    near_right = abs(px_now - l.x_max) < 0.13 and self.facing < 0
                    if (near_left or near_right) and (l.z_top - 0.14 <= chest_z <= l.z_top + 0.05):
                        target_x = (l.x_min + 0.13) if near_left else (l.x_max - 0.13)
                        self.clamber_target = (target_x, l.z_top + 0.165)
                        self.clamber_timer = 7
                        break

        # Advance stretch progress smoothly if stretching
        if self.command.skill_id == SKILL_STRETCH:
            self.command.stretch_progress = min(1.0, self.command.stretch_progress + self.dt / 0.90)

        # --- 4-Phase Cat Pounce Controller (Crouch Aim -> Ballistic Launch -> Aerial Arc -> Soft Absorb) ---
        if self._pounce_cooldown > 0:
            self._pounce_cooldown -= 1

        if self.pounce_stage == 0:
            if (
                self.command.pounce_trigger
                and grounded
                and not tumbled
                and not self.is_grabbed
                and self._pounce_cooldown == 0
            ):
                # Enter Phase 1: 0.20s Anticipation Crouch Aim (latch wall-kick plan if armed!)
                self.pounce_stage = 1
                self._pounce_timer = 6
                self._pounce_target = (self.command.pounce_target_x, self.command.pounce_target_z)
                if self.command.wall_kick_armed:
                    self._pounce_wall_kick = (
                        self.command.wall_kick_wall_x,
                        self.command.wall_kick_target_x,
                        self.command.wall_kick_target_z,
                    )
                else:
                    self._pounce_wall_kick = None
        elif self.pounce_stage == 1:
            self._pounce_timer -= 1
            if self._pounce_timer <= 0:
                if grounded and not tumbled and not self.is_grabbed:
                    # Enter Phase 2: Clamped Realistic Ballistic Launch!
                    lvx, lvz = self._compute_ballistic_launch(px_now, pz_now, self._pounce_target[0], self._pounce_target[1])
                    self.data.qvel[self.root_qvel_idx[0]] = lvx
                    self.data.qvel[self.root_qvel_idx[1]] = lvz
                    self.data.qvel[self.root_qvel_idx[3]] = -0.35  # subtle nose-up takeoff pitch
                    self.pounce_stage = 2
                    self._pounce_timer = 4
                    self._pounce_cooldown = 28
                    self.command.pounce_trigger = False
                else:
                    self.pounce_stage = 0
        elif self.pounce_stage == 2:
            if self._pounce_timer > 0:
                self._pounce_timer -= 1
            elif grounded:
                # Enter Phase 4: 0.16s Soft Landing Absorption!
                self.pounce_stage = 3
                self._pounce_timer = 5
                self._pounce_wall_kick = None
        elif self.pounce_stage == 3:
            self._pounce_timer -= 1
            if self._pounce_timer <= 0:
                self.pounce_stage = 0

        # Active effective skill (override with POUNCE while mid-pounce or RECOVER if tumbled/grabbed)
        eff_skill = self.command.skill_id
        if self.is_grabbed or (tumbled and self.pounce_stage == 0):
            eff_skill = SKILL_RECOVER
        elif self.pounce_stage > 0:
            eff_skill = SKILL_POUNCE

        # Advance CPG phase smoothly for locomotion skills
        spd_cmd = abs(self.command.target_vx)
        if eff_skill in (SKILL_TROT, SKILL_BOUND) and spd_cmd >= 0.08:
            base_freq = 2.0 + 1.35 * spd_cmd
            freq = max(1.2, base_freq + 0.55 * float(self.smooth_action[10]))
            self.gait_phase = (self.gait_phase + 2.0 * math.pi * freq * self.dt) % (2.0 * math.pi)
        self.sim_time += self.dt

        # Compute PMTG target: skill-specific biomechanical pose + per-skill bounded RL residual!
        q_cpg = compute_cpg_pose(
            skill_id=eff_skill,
            phase=self.gait_phase,
            speed_abs=spd_cmd,
            time_s=self.sim_time,
            pounce_stage=self.pounce_stage if eff_skill == SKILL_POUNCE else (2 if not grounded else 0),
            stretch_progress=self.command.stretch_progress,
            is_grabbed=self.is_grabbed,
            wide_brace=self.command.wide_brace,
            pet_happy=self.command.pet_happy,
        )
        res_scale = SKILL_RESIDUAL_SCALES[eff_skill]
        q_target = np.clip(q_cpg + res_scale * self.smooth_action[:10], self.act_low, self.act_high)

        # Random external perturbation push during training (robustness!)
        if not live_mode and self.domain_rand and self.worker_role in ("multi_ledge", "toss_recover"):
            self._push_timer -= 1
            if self._push_timer <= 0:
                if self.rng.random() < 0.35:
                    self.apply_poke_impulse(float(self.rng.uniform(-1.0, 1.0)), float(self.rng.uniform(0.0, 0.45)))
                self._push_timer = int(self.rng.integers(60, 145))

        # Update stateful one-way ledge latches BEFORE substeps
        self.world.set_ledges(
            self.world.ledges,
            self.data,
            body_x=px_now,
            min_all_z=self._min_all_body_z(),
            min_paw_z=self._min_paw_z(),
            body_vz=float(self.data.qvel[self.root_qvel_idx[1]]),
            drop_through=self.command.drop_through,
            is_grabbed=self.is_grabbed,
        )

        # 8 MuJoCo substeps (240 Hz PD torque control + 2D Cat Vestibular Righting Torque)
        sub_dt = float(self.model.opt.timestep)
        torque_sq_acc = 0.0
        rp_dof = self.root_qvel_idx[3]

        for _ in range(self.substeps):
            self._lock_planar_yaw()
            q = self.data.qpos[self.act_qpos_idx]
            qd = self.data.qvel[self.act_qvel_idx]
            tau = self._kp * (q_target - q) - self._kd * qd
            lim = TORQUE_LIMITS * self._torque_scale
            tau = np.clip(tau, -lim, lim)
            self.data.ctrl[:10] = tau
            self.data.ctrl[10] = self._compute_neck_torque()
            torque_sq_acc += float(np.mean((tau / TORQUE_LIMITS) ** 2))

            # Bounded 2D Cat Vestibular Righting Reflex (smooth mid-air & upside-down recovery!)
            self.data.qfrc_applied[rp_dof] = 0.0
            if not self.is_grabbed:
                p_cur = _wrap_angle(float(self.data.qpos[self.root_qpos_idx[3]]))
                vp_cur = float(self.data.qvel[rp_dof])
                if (not grounded and self.air_time > 0.05) or abs(p_cur) > 0.95:
                    vz_s = float(self.data.qvel[self.root_qvel_idx[1]])
                    des_p = float(np.clip(-0.10 * vz_s, -0.25, 0.25)) if not grounded else 0.0
                    err = math.atan2(math.sin(des_p - p_cur), math.cos(des_p - p_cur))
                    if abs(err) > 2.95:
                        err = math.pi if vp_cur >= 0.0 else -math.pi
                    right_tau = float(np.clip(4.8 * err - 0.52 * vp_cur, -2.8, 2.8))
                    self.data.qfrc_applied[rp_dof] = right_tau

            self.world.keep_velocities(self.data)
            mujoco.mj_step(self.model, self.data)
            self._lock_planar_yaw()
            self.data.qpos[self.root_qpos_idx[3]] = _wrap_angle(float(self.data.qpos[self.root_qpos_idx[3]]))

            bx = float(self.data.qpos[self.root_qpos_idx[0]])
            vz_now = float(self.data.qvel[self.root_qvel_idx[1]])
            if not live_mode:
                self.world.step_ledges(
                    sub_dt, self.data, bx, self._min_all_body_z(), self._min_paw_z(),
                    vz_now, self.command.drop_through, self.is_grabbed
                )
            else:
                self.world.set_ledges(
                    self.world.ledges, self.data, bx, self._min_all_body_z(), self._min_paw_z(),
                    vz_now, self.command.drop_through, self.is_grabbed
                )

        self.step_count += 1
        curr_amp = self._get_amp_frame()
        self.last_amp_frame = curr_amp

        # --- Skill-Conditioned Task Reward (Anti-Reward-Hacking & Anti-Jitter) ---
        px = float(self.data.qpos[self.root_qpos_idx[0]])
        pz = float(self.data.qpos[self.root_qpos_idx[1]])
        pitch = float(self.data.qpos[self.root_qpos_idx[3]])
        vx = float(self.data.qvel[self.root_qvel_idx[0]])
        surf_z = self.world.highest_surface_under(px, pz + 0.05)
        h_above = pz - surf_z

        # Skill-specific target height & pitch
        target_h_map = {
            SKILL_IDLE: 0.144, SKILL_SIT: 0.105, SKILL_LOAF: 0.078, SKILL_STRETCH: 0.125,
            SKILL_TROT: 0.144, SKILL_BOUND: 0.146, SKILL_POUNCE: 0.144, SKILL_RECOVER: 0.144,
        }
        target_p_map = {
            SKILL_IDLE: 0.0, SKILL_SIT: -0.22, SKILL_LOAF: 0.04, SKILL_STRETCH: 0.12,
            SKILL_TROT: 0.02, SKILL_BOUND: 0.04, SKILL_POUNCE: 0.0, SKILL_RECOVER: 0.0,
        }
        target_h = target_h_map[eff_skill]
        target_pitch = target_p_map[eff_skill]

        r_upright = math.exp(-3.5 * (pitch - target_pitch) ** 2)
        upright_gate = math.exp(-2.5 * (pitch - target_pitch) ** 2)

        # 1. Velocity tracking (strictly upright-gated)
        v_err = vx - self.command.target_vx
        r_vel_g = math.exp(-3.0 * v_err * v_err)
        if abs(self.command.target_vx) > 0.12:
            v_prog = max(-0.5, min(1.0, (vx * math.copysign(1.0, self.command.target_vx)) / abs(self.command.target_vx)))
            r_vel = (0.55 * r_vel_g + 0.45 * v_prog) * upright_gate
        else:
            r_vel = r_vel_g * upright_gate

        # 2. Posture height tracking (when grounded)
        r_posture = math.exp(-40.0 * (h_above - target_h) ** 2) * upright_gate if grounded else 0.5 * upright_gate

        # 3. Strong serenity bonus for calm skills (eliminates IDLE/SIT/LOAF creep!)
        r_still = 0.0
        if eff_skill in (SKILL_IDLE, SKILL_SIT, SKILL_LOAF):
            qd_norm = float(np.mean(self.data.qvel[self.act_qvel_idx] ** 2))
            r_still = 0.55 * math.exp(-2.0 * qd_norm) * math.exp(-18.0 * vx * vx) * upright_gate

        # 4. Rhythmic 4-paw contact quality (discourages limping or sliding on belly)
        paw_touches = float(np.sum(self.data.sensordata[:4] > 0.05))
        belly_touch = float(self.data.sensordata[4] > 0.05)
        if eff_skill in (SKILL_IDLE, SKILL_SIT):
            r_contact = 0.25 * (paw_touches / 4.0) - 0.15 * belly_touch
        elif eff_skill in (SKILL_TROT, SKILL_BOUND):
            # Ideal trot/bound has 1-3 paws in contact at any instant (not 0 stuck flying, not belly dragging)
            r_contact = (0.20 if 1.0 <= paw_touches <= 3.0 else 0.05) - 0.30 * belly_touch
        else:
            r_contact = 0.15 * upright_gate

        # 5. Goal / elevation progress on multi-ledge role
        dist_goal = math.hypot(self.command.goal_x - px, self.command.goal_z - pz)
        r_goal = 0.35 * math.exp(-1.8 * dist_goal * dist_goal) * r_upright

        # 6. Action smoothness + 2nd-order Action Jerk penalty (kills jitter!)
        act_delta = float(np.mean((self.smooth_action - self.prev_action) ** 2))
        act_jerk = float(np.mean((self.smooth_action - 2.0 * self.prev_action + self.prev2_action) ** 2))
        act_mag = float(np.mean(self.smooth_action[:10] ** 2))
        r_reg = -0.05 * act_delta - 0.06 * act_jerk - 0.03 * act_mag - 0.015 * (torque_sq_acc / self.substeps)

        r_alive = 0.40 * upright_gate

        task_reward = float(
            1.40 * r_vel
            + 0.65 * r_posture
            + 0.45 * r_upright
            + r_still
            + r_contact
            + r_goal
            + r_alive
            + r_reg
        )

        self.prev2_action = self.prev_action.copy()
        self.prev_action = self.smooth_action.copy()

        if not live_mode:
            self._cmd_timer -= 1
            if self._cmd_timer <= 0:
                self._sample_command()

        terminated = False
        if not np.all(np.isfinite(self.data.qpos)) or abs(px) > 12.0 or pz < -1.0 or pz > 8.0:
            terminated = True

        truncated = (not live_mode) and (self.step_count >= self.max_steps)

        # Skill-conditioned AMP transition: [prev_amp (36), curr_amp (36), skill_onehot (8)] = 80 dims
        amp_trans = np.concatenate([prev_amp, curr_amp, skill_onehot(eff_skill)], axis=0)

        info = {
            "amp_transition": amp_trans,
            "task_reward": task_reward,
            "r_vel": r_vel,
            "r_upright": r_upright,
            "h_above": h_above,
            "vx": vx,
            "skill_id": eff_skill,
            "success": (abs(v_err) < 0.25 and r_upright > 0.70),
        }
        return self._get_obs(), task_reward, terminated, truncated, info

    def get_render_pose(self) -> dict[str, Any]:
        """Export lightweight 2.5D pose & expression telemetry for 60 FPS Swift interpolation."""
        body_names = (
            "pelvis", "chest", "head", "ear_l", "ear_r",
            "fl_upper", "fl_lower", "fr_upper", "fr_lower",
            "bl_upper", "bl_lower", "br_upper", "br_lower",
            "tail_1", "tail_2", "tail_3",
        )
        bodies: dict[str, list[float]] = {}
        for name in body_names:
            bid = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_BODY, name)
            pos = self.data.xpos[bid]
            mat = self.data.xmat[bid].reshape(3, 3)
            pitch_world = math.atan2(float(mat[0, 2]), float(mat[2, 2]))
            bodies[name] = [round(float(pos[0]), 4), round(float(pos[2]), 4), round(pitch_world, 4)]

        sites: dict[str, list[float]] = {}
        for k, sid in self.site_ids.items():
            p = self.data.site_xpos[sid]
            sites[k] = [round(float(p[0]), 4), round(float(p[2]), 4)]

        px = float(self.data.qpos[self.root_qpos_idx[0]])
        pz = float(self.data.qpos[self.root_qpos_idx[1]])
        surf_z = self.world.highest_surface_under(px, pz + 0.05)

        return {
            "bodies": bodies,
            "sites": sites,
            "facing": self.facing,
            "view_yaw": round(float(self.command.view_yaw_target), 3),
            "head_tilt": round(float(self.command.head_tilt), 3),
            "skill_id": int(self.command.skill_id),
            "pounce_stage": int(self.pounce_stage),
            "clamber": bool(self.clamber_timer > 0),
            "wall_kick": bool(self.wall_kick_timer > 0 or self.wall_kick_cooldown > 7),
            "wall_kick_side": float(self.wall_kick_side),
            "surface_z": round(float(surf_z), 4),
            "h_above": round(float(max(0.0, pz - surf_z - 0.142)), 4),
            "vz": round(float(self.data.qvel[self.root_qvel_idx[1]]), 3),
            "vx": round(float(self.data.qvel[self.root_qvel_idx[0]]), 3),
            "land_impact": round(float(self.last_land_impact), 3),
            "look": [round(self.command.look_x, 4), round(self.command.look_z, 4)],
            "grabbed": self.is_grabbed,
            "contacts": [bool(c > 0.05) for c in self.data.sensordata[:5]],
        }

    def get_debug_state(
        self,
        obs: np.ndarray,
        action: np.ndarray,
        final_target: tuple[float, float],
        plan_pts: list[list[float]] | None = None,
    ) -> dict[str, Any]:
        """Export exact ground-truth MuJoCo level, parkour walls, RL terrain sensors, and model diagnostics."""
        from ada.motion.cpg import SKILL_NAMES
        from ada.sim.world import SCAN_OFFSETS

        px = float(self.data.qpos[self.root_qpos_idx[0]])
        pz = float(self.data.qpos[self.root_qpos_idx[1]])
        pitch = _wrap_angle(float(self.data.qpos[self.root_qpos_idx[3]]))
        vx = float(self.data.qvel[self.root_qvel_idx[0]])
        vz = float(self.data.qvel[self.root_qvel_idx[1]])
        min_paw = self._min_paw_z()
        min_all = self._min_all_body_z()
        down_scan, up_scan, corners = self.world.compute_terrain_sensors(px, min_paw, self.facing)

        # Reconstruct exact world coordinates of the 5 down_scan and 5 up_scan points the RL model sees!
        down_pts: list[list[float]] = []
        up_pts: list[list[float]] = []
        for j, dx_loc in enumerate(SCAN_OFFSETS):
            sx = px + float(dx_loc) * self.facing
            dz_down = float(down_scan[j]) * 0.70
            down_pts.append([round(sx, 4), round(min_paw + dz_down, 4)])
            if float(up_scan[j]) < 0.99:
                dz_up = float(up_scan[j]) * 0.80
                up_pts.append([round(sx, 4), round(min_paw + dz_up, 4)])

        corner_pts: list[list[float]] = []
        for k in range(3):
            cdx = float(corners[k * 3 + 0]) * 1.5
            cdz = float(corners[k * 3 + 1]) * 0.9
            if abs(cdx) > 1e-4 or abs(cdz) > 1e-4:
                corner_pts.append([round(px + cdx * self.facing, 4), round(min_paw + cdz, 4)])

        sid = int(np.clip(self.command.skill_id, 0, len(SKILL_NAMES) - 1))
        return {
            "sim_ledges": self.world.get_debug_ledges(),
            "sim_walls": self.world.get_debug_walls(),
            "down_pts": down_pts,
            "up_pts": up_pts,
            "corner_pts": corner_pts,
            "plan_pts": plan_pts or [],
            "goal": [round(float(self.command.goal_x), 4), round(float(self.command.goal_z), 4)],
            "final_target": [round(float(final_target[0]), 4), round(float(final_target[1]), 4)],
            "min_paw_z": round(min_paw, 4),
            "min_all_z": round(min_all, 4),
            "px": round(px, 3),
            "pz": round(pz, 3),
            "pitch": round(pitch, 3),
            "vx": round(vx, 3),
            "vz": round(vz, 3),
            "cmd_vx": round(float(self.command.target_vx), 3),
            "drop_through": bool(self.command.drop_through),
            "skill_name": SKILL_NAMES[sid],
            "obs_min": round(float(np.min(obs)), 2),
            "obs_max": round(float(np.max(obs)), 2),
            "act_norm": round(float(np.linalg.norm(action)), 2),
            "act_max": round(float(np.max(np.abs(action))), 2),
        }
