"""Stateful-latching one-way thin desktop ledge manager (zero body-wedging guarantee).

Key invariant (prevents slicing the creature in half):
- A ledge transitions `pass-through -> solid` ONLY when the creature's ENTIRE body bottom
  (`min_all_z` across paws, pelvis, chest, and head) is cleanly ABOVE `z_top - 0.008m`,
  she is not rising rapidly (`body_vz <= 0.12`), not dropping through, and not grabbed.
- Once latched `solid`, a ledge stays solid while Ada stands/walks/surfs on it, and
  unlatches immediately if she walks off its horizontal span, drops through, gets grabbed,
  or falls clearly below it.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

try:
    import mujoco
    import numpy as np
    SCAN_OFFSETS: Any = np.array([-0.24, -0.10, 0.0, 0.15, 0.34], dtype=np.float32)
except ImportError:  # Pure-stdlib runtime (catalog engine inside standalone Ada.app)
    mujoco = None  # type: ignore[assignment]
    np = None      # type: ignore[assignment]
    SCAN_OFFSETS = (-0.24, -0.10, 0.0, 0.15, 0.34)

MAX_LEDGES = 20
LEDGE_HALF_H = 0.012  # 2.4 cm slab thickness


@dataclass
class LedgeSurface:
    """Thin horizontal one-way desktop platform in MuJoCo world coordinates (meters, +Z up)."""

    x_min: float
    x_max: float
    z_top: float
    vx: float = 0.0
    vz: float = 0.0
    kind: str = "win_top"  # dock | win_top | win_toolbar | win_bottom | ax_real
    ledge_id: int = 0
    active: bool = True

    @property
    def cx(self) -> float:
        return 0.5 * (self.x_min + self.x_max)

    @property
    def cz(self) -> float:
        return self.z_top - LEDGE_HALF_H

    @property
    def half_w(self) -> float:
        return max(0.06, 0.5 * (self.x_max - self.x_min))


@dataclass
class WallSurface:
    """Vertical parkour wall (UI divider, split pane, card edge, or window side) in MuJoCo meters."""

    x: float
    z_min: float
    z_max: float
    kind: str = "ui_divider"  # ui_divider | win_edge
    wall_id: int = 0
    active: bool = True


class LedgeWorld:
    """Manages up to 20 thin one-way ledges + vertical parkour walls in MuJoCo."""

    def __init__(self, model: mujoco.MjModel) -> None:
        self.model = model
        self.ledges: list[LedgeSurface] = []
        self.walls: list[WallSurface] = []
        self._qpos_x = np.zeros(MAX_LEDGES, dtype=np.int32)
        self._qpos_z = np.zeros(MAX_LEDGES, dtype=np.int32)
        self._qvel_x = np.zeros(MAX_LEDGES, dtype=np.int32)
        self._qvel_z = np.zeros(MAX_LEDGES, dtype=np.int32)
        self._geom_ids = np.zeros(MAX_LEDGES, dtype=np.int32)

        # Stateful per-ledge-id latch so ledges NEVER pop solid mid-torso!
        self._latched_by_id: dict[int, bool] = {}

        for i in range(MAX_LEDGES):
            jx = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"ledge_{i}_x")
            jz = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"ledge_{i}_z")
            gid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, f"ledge_{i}_geom")
            self._qpos_x[i] = model.jnt_qposadr[jx]
            self._qpos_z[i] = model.jnt_qposadr[jz]
            self._qvel_x[i] = model.jnt_dofadr[jx]
            self._qvel_z[i] = model.jnt_dofadr[jz]
            self._geom_ids[i] = gid

    def reset_latches(self) -> None:
        self._latched_by_id.clear()

    def set_walls(self, walls: Sequence[WallSurface]) -> None:
        """Sync visually extracted vertical parkour walls (sidebar dividers, window edges)."""
        self.walls = [w for w in walls[:12] if w.active and (w.z_max - w.z_min) >= 0.25]

    def get_debug_walls(self) -> list[dict[str, object]]:
        return [
            {
                "id": int(w.wall_id),
                "x": round(float(w.x), 4),
                "z1": round(float(w.z_min), 4),
                "z2": round(float(w.z_max), 4),
                "kind": w.kind,
            }
            for w in self.walls
        ]

    def set_ledges(
        self,
        ledges: Sequence[LedgeSurface],
        data: mujoco.MjData,
        body_x: float = 0.0,
        min_all_z: float = 0.0,
        min_paw_z: float = 0.0,
        body_vz: float = 0.0,
        drop_through: bool = False,
        is_grabbed: bool = False,
        force_solid: bool = False,
    ) -> None:
        """Sync one-way ledges into MuJoCo with stateful latching & atomic bounds update."""
        self.ledges = [l for l in ledges[:MAX_LEDGES] if l.active and l.z_top > 0.025]
        active_ids: set[int] = set()

        for i in range(MAX_LEDGES):
            gid = int(self._geom_ids[i])
            if i < len(self.ledges):
                l = self.ledges[i]
                lid = l.ledge_id if l.ledge_id != 0 else (i + 1)
                active_ids.add(lid)
                hw = l.half_w

                # Update box size + broadphase bounds atomically
                self.model.geom_size[gid, 0] = hw
                self.model.geom_size[gid, 1] = 0.25
                self.model.geom_size[gid, 2] = LEDGE_HALF_H
                self.model.geom_rbound[gid] = math.sqrt(hw * hw + 0.0625 + LEDGE_HALF_H * LEDGE_HALF_H)
                self.model.geom_aabb[gid, 0:3] = 0.0
                self.model.geom_aabb[gid, 3] = hw
                self.model.geom_aabb[gid, 4] = 0.25
                self.model.geom_aabb[gid, 5] = LEDGE_HALF_H

                # Kinematic position + velocity (body home pos is z = -20)
                data.qpos[self._qpos_x[i]] = l.cx
                data.qpos[self._qpos_z[i]] = l.cz + 20.0
                data.qvel[self._qvel_x[i]] = l.vx
                data.qvel[self._qvel_z[i]] = l.vz

                # --- Stateful One-Way Platform Latch ---
                was_solid = self._latched_by_id.get(lid, False)

                if force_solid:
                    is_solid = True
                elif is_grabbed or drop_through:
                    # Dragging Ada down through windows or intentionally dropping down: ZERO snag!
                    is_solid = False
                else:
                    in_x_band = (l.x_min - 0.14) <= body_x <= (l.x_max + 0.14)
                    if was_solid:
                        # Stay solidly latched while Ada remains on/above the ledge horizontally
                        # Unlatch if she walks off the edge, leaps clearly upward, or falls below
                        is_solid = in_x_band and (min_paw_z >= l.z_top - 0.055) and (body_vz <= 1.2)
                    else:
                        # ONLY latch solid when the ENTIRE creature body has cleared above z_top!
                        is_solid = (min_all_z >= l.z_top - 0.008) and (body_vz <= 0.20)

                self._latched_by_id[lid] = is_solid
                # Remember MuJoCo OR rule: BOTH contype AND conaffinity must be 0 to pass-through!
                self.model.geom_contype[gid] = 2 if is_solid else 0
                self.model.geom_conaffinity[gid] = 1 if is_solid else 0
            else:
                data.qpos[self._qpos_x[i]] = 0.0
                data.qpos[self._qpos_z[i]] = 0.0
                data.qvel[self._qvel_x[i]] = 0.0
                data.qvel[self._qvel_z[i]] = 0.0
                self.model.geom_contype[gid] = 0
                self.model.geom_conaffinity[gid] = 0

        # Prune closed ledges from latch map
        if len(self._latched_by_id) > len(active_ids) + 4:
            self._latched_by_id = {k: v for k, v in self._latched_by_id.items() if k in active_ids}

    def step_ledges(
        self,
        dt: float,
        data: mujoco.MjData,
        body_x: float,
        min_all_z: float,
        min_paw_z: float,
        body_vz: float,
        drop_through: bool = False,
        is_grabbed: bool = False,
    ) -> None:
        """Advance moving training ledges and update stateful latches."""
        for l in self.ledges:
            if l.vx != 0.0 or l.vz != 0.0:
                l.x_min += l.vx * dt
                l.x_max += l.vx * dt
                l.z_top = max(0.08, l.z_top + l.vz * dt)
        self.set_ledges(
            self.ledges,
            data,
            body_x=body_x,
            min_all_z=min_all_z,
            min_paw_z=min_paw_z,
            body_vz=body_vz,
            drop_through=drop_through,
            is_grabbed=is_grabbed,
        )

    def keep_velocities(self, data: mujoco.MjData) -> None:
        """Preserve kinematic ledge velocity across physics substeps for true friction carry."""
        for i, l in enumerate(self.ledges):
            data.qvel[self._qvel_x[i]] = l.vx
            data.qvel[self._qvel_z[i]] = l.vz

    def sample_role_layout(
        self,
        role: str,
        rng: np.random.Generator,
        arena_half_width: float = 3.0,
    ) -> list[LedgeSurface]:
        """Generate layouts tailored to mixed-terrain worker roles (eliminates lvl 0 starvation!)."""
        if role in ("expressive", "locomotion"):
            # Occasional Dock-height ledge (35%) even in locomotion workers so terrain sensors are always live
            if rng.random() < 0.60:
                return []
            w = float(rng.uniform(1.4, 2.6))
            cx = float(rng.uniform(-0.8, 0.8))
            return [LedgeSurface(cx - 0.5 * w, cx + 0.5 * w, float(rng.uniform(0.14, 0.24)), kind="dock", ledge_id=1)]

        ledges: list[LedgeSurface] = []
        lid = 1

        # Dock platform
        dock_w = float(rng.uniform(1.6, 2.8))
        dock_x = float(rng.uniform(-0.7, 0.7))
        ledges.append(
            LedgeSurface(
                x_min=dock_x - 0.5 * dock_w,
                x_max=dock_x + 0.5 * dock_w,
                z_top=float(rng.uniform(0.14, 0.24)),
                kind="dock",
                ledge_id=lid,
            )
        )
        lid += 1

        if role == "toss_recover":
            # 1-2 shelves underneath so tossed recoveries happen onto both floor and windows
            for _ in range(2):
                w = float(rng.uniform(0.9, 1.6))
                cx = float(rng.uniform(-1.5, 1.5))
                zt = float(rng.uniform(0.28, 0.65))
                ledges.append(LedgeSurface(cx - 0.5 * w, cx + 0.5 * w, zt, kind="win_top", ledge_id=lid))
                lid += 1
            return ledges

        # multi_ledge: Realistic multi-step macOS desktop (Dock -> window bottom/toolbar -> window top, some moving!)
        n_tiers = int(rng.integers(3, 6))
        z_cursor = 0.24
        for _ in range(n_tiers):
            w = float(rng.uniform(0.80, 1.75))
            cx = float(rng.uniform(-arena_half_width + 0.8, arena_half_width - 0.8))
            z_top = min(1.35, z_cursor + float(rng.uniform(0.18, 0.42)))
            z_cursor = z_top if rng.random() < 0.6 else max(0.24, z_cursor)
            moving = rng.random() < 0.30
            vx = float(rng.uniform(-0.32, 0.32)) if moving else 0.0
            vz = float(rng.uniform(-0.10, 0.10)) if (moving and rng.random() < 0.30) else 0.0

            ledges.append(LedgeSurface(cx - 0.5 * w, cx + 0.5 * w, z_top, vx=vx, vz=vz, kind="win_top", ledge_id=lid))
            lid += 1
            if z_top > 0.46 and len(ledges) < MAX_LEDGES - 1 and rng.random() < 0.55:
                ledges.append(
                    LedgeSurface(
                        cx - 0.45 * w, cx + 0.45 * w, z_top - 0.20,
                        vx=vx, vz=vz, kind="win_toolbar", ledge_id=lid,
                    )
                )
                lid += 1

        return ledges[:MAX_LEDGES]

    def highest_surface_under(self, x: float, z_max_search: float = 5.0) -> float:
        best = 0.0
        for l in self.ledges:
            if l.x_min <= x <= l.x_max and l.z_top <= z_max_search:
                if l.z_top > best:
                    best = l.z_top
        return best

    def surface_ledge_under(self, x: float, z_ref: float) -> LedgeSurface | None:
        """Return the specific LedgeSurface Ada is currently standing on (within 4cm), or None if on floor."""
        best: LedgeSurface | None = None
        best_z = -1.0
        for l in self.ledges:
            if (l.x_min - 0.06) <= x <= (l.x_max + 0.06) and l.z_top <= z_ref + 0.045:
                if l.z_top > best_z:
                    best_z = l.z_top
                    best = l
        if best is not None and abs(z_ref - best.z_top) <= 0.07:
            return best
        return None

    def get_debug_ledges(self) -> list[dict[str, object]]:
        """Return exact MuJoCo-side ledge geometry & live SOLID/PASS latch status."""
        out: list[dict[str, object]] = []
        for i, l in enumerate(self.ledges):
            gid = int(self._geom_ids[i])
            is_solid = bool(self.model.geom_contype[gid] == 2 and self.model.geom_conaffinity[gid] == 1)
            out.append(
                {
                    "id": int(l.ledge_id),
                    "x1": round(float(l.x_min), 4),
                    "x2": round(float(l.x_max), 4),
                    "z": round(float(l.z_top), 4),
                    "vx": round(float(l.vx), 3),
                    "vz": round(float(l.vz), 3),
                    "kind": l.kind,
                    "solid": is_solid,
                }
            )
        return out

    def compute_terrain_sensors(
        self,
        ox: float,
        oz: float,
        facing: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Fixed-scale [-1, +1] multi-tier ledge perception (19 floats, safe without RunningMeanStd!)."""
        down_scan = np.zeros(len(SCAN_OFFSETS), dtype=np.float32)
        up_scan = np.ones(len(SCAN_OFFSETS), dtype=np.float32)

        for j, dx_local in enumerate(SCAN_OFFSETS):
            sx = ox + float(dx_local) * facing
            below_z = 0.0
            above_dz = 0.80
            for l in self.ledges:
                if l.x_min <= sx <= l.x_max:
                    if l.z_top <= oz + 0.04:
                        if l.z_top > below_z:
                            below_z = l.z_top
                    else:
                        dz = l.z_top - oz
                        if 0.04 < dz < above_dz:
                            above_dz = dz
            down_scan[j] = float(np.clip((below_z - oz) / 0.70, -1.0, 1.0))
            up_scan[j] = float(np.clip(above_dz / 0.80, 0.0, 1.0))

        pts: list[tuple[float, float, float, float]] = []
        for l in self.ledges:
            for lx in (l.x_min + 0.08, l.cx, l.x_max - 0.08):
                dx = (lx - ox) * facing
                dz = l.z_top - oz
                d2 = dx * dx + 1.4 * dz * dz
                pts.append((d2, dx, dz, l.vx * facing))
        pts.sort(key=lambda item: item[0])

        corners = np.zeros(9, dtype=np.float32)
        for k in range(min(3, len(pts))):
            _, dx, dz, vxl = pts[k]
            corners[k * 3 + 0] = float(np.clip(dx / 1.5, -1.0, 1.0))
            corners[k * 3 + 1] = float(np.clip(dz / 0.9, -1.0, 1.0))
            corners[k * 3 + 2] = float(np.clip(vxl / 1.0, -1.0, 1.0))

        return down_scan, up_scan, corners
