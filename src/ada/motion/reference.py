"""Skill-Conditioned AMP Reference Motion Library for Chibi Spirit-Fox Ada v2.

Each transition is an 80-D vector: [s_t^amp (36), s_{t+1}^amp (36), skill_onehot (8)].
Conditioning the AMP discriminator on `skill_onehot` ensures SIT is only scored against
SIT, STRETCH against STRETCH, TROT against TROT, etc. — eliminating cross-skill conflict!
"""

from __future__ import annotations

import math
from pathlib import Path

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
    SKILL_SIT,
    SKILL_STRETCH,
    SKILL_TROT,
    compute_cpg_pose,
    skill_onehot,
)

AMP_FRAME_DIM = 36
AMP_TRANS_DIM = AMP_FRAME_DIM * 2 + NUM_SKILLS  # 80 dims


def extract_amp_frame(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    act_qpos_idx: np.ndarray,
    act_qvel_idx: np.ndarray,
    root_qpos_idx: tuple[int, int, int, int],
    root_qvel_idx: tuple[int, int, int, int],
    site_ids: dict[str, int],
    surface_z: float,
    facing: float = 1.0,
) -> np.ndarray:
    """Extract fixed-scale 36-D local-body-frame AMP state."""
    rx_i, rz_i, _ry_i, rp_i = root_qpos_idx
    rvx_i, rvz_i, _rvy_i, rvp_i = root_qvel_idx

    px = float(data.qpos[rx_i])
    pz = float(data.qpos[rz_i])
    pitch = float(data.qpos[rp_i])
    vx_local = float(data.qvel[rvx_i]) * facing
    vz = float(data.qvel[rvz_i])
    vpitch = float(data.qvel[rvp_i])

    h_above = float(np.clip((pz - surface_z) / 0.25, -0.5, 3.0))
    q_act = (data.qpos[act_qpos_idx].astype(np.float32)) / 1.6
    qd_act = np.clip(data.qvel[act_qvel_idx].astype(np.float32), -14.0, 14.0) / 10.0

    rel_sites = np.empty(10, dtype=np.float32)
    for k, name in enumerate(("paw_fl", "paw_fr", "paw_bl", "paw_br", "head")):
        pos = data.site_xpos[site_ids[name]]
        rel_sites[k * 2 + 0] = np.clip((float(pos[0]) - px) * facing / 0.25, -1.5, 1.5)
        rel_sites[k * 2 + 1] = np.clip((float(pos[2]) - pz) / 0.25, -1.5, 1.5)

    return np.concatenate(
        [
            np.array(
                [
                    h_above,
                    math.cos(pitch),
                    math.sin(pitch),
                    np.clip(vx_local, -2.5, 2.5) / 1.5,
                    np.clip(vz, -3.5, 3.5) / 2.5,
                    np.clip(vpitch, -10.0, 10.0) / 6.0,
                ],
                dtype=np.float32,
            ),
            q_act,
            qd_act,
            rel_sites,
        ]
    )


class ReferenceMotionLibrary:
    """Bank of skill-conditioned 30 Hz chibi spirit-fox AMP transitions."""

    def __init__(self, xml_path: str | Path, dt: float = 1.0 / 30.0) -> None:
        self.dt = dt
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)

        act_qpos_idx = np.array(
            [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)] for n in ACTUATED_JOINT_NAMES],
            dtype=np.int32,
        )
        act_qvel_idx = np.array(
            [model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)] for n in ACTUATED_JOINT_NAMES],
            dtype=np.int32,
        )
        root_qpos_idx = (
            int(model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_x")]),
            int(model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_z")]),
            int(model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_yaw")]),
            int(model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_pitch")]),
        )
        root_qvel_idx = (
            int(model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_x")]),
            int(model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_z")]),
            int(model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_yaw")]),
            int(model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "root_pitch")]),
        )
        site_ids = {
            "paw_fl": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "paw_fl_site"),
            "paw_fr": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "paw_fr_site"),
            "paw_bl": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "paw_bl_site"),
            "paw_br": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "paw_br_site"),
            "head": mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "head_site"),
        }

        # (skill_id, duration, speed, freq, z_base, pitch_base, hop_amp)
        specs = [
            (SKILL_IDLE,    1.8, 0.00, 0.0, 0.145,  0.00, 0.000),
            (SKILL_SIT,     1.8, 0.00, 0.0, 0.105, -0.24, 0.000),
            (SKILL_LOAF,    1.8, 0.00, 0.0, 0.075,  0.04, 0.000),
            (SKILL_STRETCH, 1.0, 0.00, 0.0, 0.130,  0.15, 0.000),
            (SKILL_TROT,    2.0, 0.55, 2.5, 0.144,  0.02, 0.010),
            (SKILL_BOUND,   2.0, 1.05, 3.2, 0.146,  0.05, 0.032),
            (SKILL_POUNCE,  1.2, 0.65, 0.0, 0.145, -0.05, 0.240),
            (SKILL_RECOVER, 1.2, 0.00, 0.0, 0.145,  0.00, 0.000),
        ]

        transitions: list[np.ndarray] = []
        self.by_skill: dict[int, np.ndarray] = {}

        for sid, dur, spd, freq, zb, pb, h_amp in specs:
            n_steps = max(6, int(round(dur / dt)))
            raw = []
            for i in range(n_steps):
                t = i * dt
                u = i / max(1, n_steps - 1)
                ph = 2.0 * math.pi * freq * t
                x = spd * t
                if sid == SKILL_POUNCE:
                    if u < 0.22:
                        p_stage, z, pitch = 1, 0.112, 0.14
                    elif u < 0.78:
                        s_arc = (u - 0.22) / 0.56
                        p_stage, z, pitch = 2, 0.12 + h_amp * math.sin(s_arc * math.pi), -0.22 * math.cos(s_arc * math.pi)
                    else:
                        p_stage, z, pitch = 3, 0.125, 0.08
                    q = compute_cpg_pose(sid, ph, spd, t, pounce_stage=p_stage)
                elif sid == SKILL_STRETCH:
                    z = zb - 0.018 * math.sin(u * math.pi)
                    pitch = pb * math.sin(u * math.pi)
                    q = compute_cpg_pose(sid, ph, spd, t, stretch_progress=u)
                else:
                    z = zb + h_amp * abs(math.sin(ph))
                    pitch = pb + (0.04 * math.sin(ph) if spd > 0.1 else 0.0)
                    q = compute_cpg_pose(sid, ph, spd, t)
                raw.append((x, z, pitch, q))

            frames = np.zeros((n_steps, AMP_FRAME_DIM), dtype=np.float32)
            for i in range(n_steps):
                x, z, pitch, q = raw[i]
                ip = max(0, i - 1)
                inext = min(n_steps - 1, i + 1)
                span = max(1, inext - ip) * dt
                xp, zp, pp, qp = raw[ip]
                xn, zn, pn, qn = raw[inext]

                data.qpos[:] = 0.0
                data.qvel[:] = 0.0
                data.qpos[root_qpos_idx[0]] = x
                data.qpos[root_qpos_idx[1]] = z
                data.qpos[root_qpos_idx[2]] = 0.0
                data.qpos[root_qpos_idx[3]] = pitch
                data.qpos[act_qpos_idx] = q

                data.qvel[root_qvel_idx[0]] = (xn - xp) / span
                data.qvel[root_qvel_idx[1]] = (zn - zp) / span
                data.qvel[root_qvel_idx[3]] = (pn - pp) / span
                data.qvel[act_qvel_idx] = (qn - qp) / span

                mujoco.mj_forward(model, data)
                frames[i] = extract_amp_frame(
                    model, data, act_qpos_idx, act_qvel_idx,
                    root_qpos_idx, root_qvel_idx, site_ids, 0.0, 1.0
                )

            oh = skill_onehot(sid)
            skill_trans = []
            for i in range(n_steps - 1):
                tr = np.concatenate([frames[i], frames[i + 1], oh], axis=0)
                transitions.append(tr)
                skill_trans.append(tr)
            self.by_skill[sid] = np.asarray(skill_trans, dtype=np.float32)

        self.transitions = np.asarray(transitions, dtype=np.float32)

    def sample(self, batch_size: int, rng: np.random.Generator | None = None) -> np.ndarray:
        if rng is None:
            idx = np.random.randint(0, len(self.transitions), size=batch_size)
        else:
            idx = rng.integers(0, len(self.transitions), size=batch_size)
        return self.transitions[idx]
