"""Ada v0.6.0-3d-catalog-rig Live Runtime Server (60 Hz Full-Catalog 3D Fox-Kitten Rig + Director).

Supports:
  --engine catalog     (default: full D01–F17 6-layer 3D skeleton + 24 blendshapes + SceneKit 3D cel)
  --engine procedural  (v0.5.0 lightweight 2D procedural IK)
  --engine rl          (v0.4.0 MuJoCo + PPO/AMP baseline)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time
import traceback
from typing import Any

from ada.catalog.fox_cat_director import FoxCatDirector
from ada.catalog.skeleton_3d import FoxKittenSkeleton3D
from ada.sim.world import LedgeSurface, WallSurface

PIXELS_PER_METER = 285.0


def _resolve_root_dir() -> Path:
    cands: list[Path] = []
    env_root = os.environ.get("ADA_ROOT")
    if env_root:
        cands.append(Path(env_root))
    cands.append(Path.cwd())
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(Path(meipass))
    try:
        exe_dir = Path(sys.executable).resolve().parent
        cands.extend([exe_dir, exe_dir.parent])
    except Exception:
        pass
    try:
        p = Path(__file__).resolve()
        if len(p.parents) > 3:
            cands.append(p.parents[3])
    except Exception:
        pass
    for c in cands:
        if (c / "VERSION").exists() or (c / "assets" / "ada_tripo_rigged" / "rig_manifest.json").exists():
            return c
    return Path.cwd()


ROOT_DIR = _resolve_root_dir()


def read_version() -> str:
    for vf in (ROOT_DIR / "VERSION", Path.cwd() / "VERSION"):
        if vf.exists():
            return vf.read_text(encoding="utf-8").strip()
    return "v1.0.3-hardened"


class AdaRuntimeServer:
    def __init__(
        self,
        engine: str = "catalog",
        ckpt_path: str | Path | None = None,
        host: str = "127.0.0.1",
        port: int = 47291,
        ppm: float = PIXELS_PER_METER,
    ) -> None:
        self.engine = engine
        self.version = read_version()
        self.host = host
        self.port = port
        self.ppm = ppm

        self._lock = threading.Lock()
        self._screen_px = (1512.0, 982.0)
        self._cursor_px = (756.0, 491.0)
        self._grab_active = False
        self._sck_active = False
        self._pending_call_target: tuple[float, float] | None = None
        self._pending_click_pos: tuple[float, float] | None = None
        self._pending_tap_ada = False
        self._pending_scroll_y = 0.0
        self._pending_space_enter: float | None = None
        self._ledges_m: list[LedgeSurface] = []
        self._walls_m: list[WallSurface] = []
        self._clients: list[socket.socket] = []
        self._running = True
        self._initial_dock_placed = False

        if self.engine == "catalog":
            self.fox3d = FoxKittenSkeleton3D(start_x=2.6, start_z=0.55)
            self.director = FoxCatDirector()
            print(f"[Ada {self.version}] Full-Catalog 60 Hz 3D Fox-Kitten Rig (D01-F17 + 24 blendshapes) ready.")
        elif self.engine == "procedural":
            from ada.procedural.fox_mind import FoxKittenMind
            from ada.procedural.physics_fox import ProceduralFoxPhysics

            self.fox2d = ProceduralFoxPhysics(start_x=2.6, start_z=0.55)
            self.mind2d = FoxKittenMind()
            print(f"[Ada {self.version}] Procedural v0.5 engine ready.")
        else:
            import torch
            from ada.brain.pet_brain import PetBrain
            from ada.rl.networks import ActorCritic
            from ada.sim.env import AdaEnv

            self.env = AdaEnv(worker_role="multi_ledge", domain_rand=False, max_steps=10**9, seed=1)
            self.obs, _ = self.env.reset(ledges=[], toss_start=False)
            self.env.data.qpos[self.env.root_qpos_idx[0]] = 2.6
            self.env.data.qpos[self.env.root_qpos_idx[1]] = 0.45
            self.rl_brain = PetBrain()
            self.ac = None
            if ckpt_path is not None and Path(ckpt_path).exists():
                ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
                if ckpt.get("obs_dim") == self.env.obs_dim and ckpt.get("act_dim") == self.env.action_dim:
                    self.ac = ActorCritic(ckpt["obs_dim"], ckpt["act_dim"])
                    self.ac.load_state_dict(ckpt["actor_critic"])
                    self.ac.eval()

    def _parse_client_input(self, msg: dict[str, Any]) -> None:
        ppm = self.ppm
        screen = msg.get("screen")
        cursor = msg.get("cursor")
        grab = bool(msg.get("grab", False))
        sck_active = bool(msg.get("sck_active", False))
        raw_ledges = msg.get("ledges", [])
        raw_walls = msg.get("walls", [])

        ledges: list[LedgeSurface] = []
        for idx, l in enumerate(raw_ledges[:20]):
            x = float(l["x"]) / ppm
            y = float(l["y"]) / ppm
            w = float(l["w"]) / ppm
            vx = max(-2.5, min(2.5, float(l.get("vx", 0.0)) / ppm))
            vz = max(-2.5, min(2.5, float(l.get("vz", 0.0)) / ppm))
            ledges.append(
                LedgeSurface(x_min=x, x_max=x + w, z_top=y, vx=vx, vz=vz, kind=str(l.get("kind", "win_top")), ledge_id=int(l.get("id", idx + 1)))
            )

        walls: list[WallSurface] = []
        for idx, w in enumerate(raw_walls[:12]):
            wx = float(w["x"]) / ppm
            y1 = float(w["y1"]) / ppm
            y2 = float(w["y2"]) / ppm
            if y2 - y1 >= 0.22:
                walls.append(WallSurface(x=wx, z_min=y1, z_max=y2, kind=str(w.get("kind", "ui_divider")), wall_id=int(w.get("id", -7000 - idx))))

        with self._lock:
            if screen and len(screen) == 2:
                self._screen_px = (max(400.0, float(screen[0])), max(300.0, float(screen[1])))
            if cursor and len(cursor) == 2:
                self._cursor_px = (float(cursor[0]), float(cursor[1]))
            call_t = msg.get("call_target")
            if call_t and len(call_t) == 2:
                self._pending_call_target = (float(call_t[0]) / ppm, float(call_t[1]) / ppm)
            click_p = msg.get("click_pos")
            if click_p and len(click_p) == 2:
                self._pending_click_pos = (float(click_p[0]) / ppm, float(click_p[1]) / ppm)
            if bool(msg.get("tap_ada", False)):
                self._pending_tap_ada = True
            scroll_y = msg.get("scroll_y")
            if scroll_y is not None:
                self._pending_scroll_y += float(scroll_y)
            space_enter = msg.get("space_enter")
            if space_enter is not None:
                self._pending_space_enter = float(space_enter)
            self._grab_active = grab
            self._sck_active = sck_active
            self._ledges_m = ledges
            self._walls_m = walls

    def _accept_loop(self, srv: socket.socket) -> None:
        while self._running:
            try:
                conn, addr = srv.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.settimeout(0.12)
                with self._lock:
                    self._clients.append(conn)
                print(f"[Ada {self.version}] Overlay connected from {addr}", flush=True)
                threading.Thread(target=self._client_reader, args=(conn,), daemon=True).start()
            except OSError:
                break

    def _client_reader(self, conn: socket.socket) -> None:
        buf = b""
        try:
            while self._running:
                try:
                    chunk = conn.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf += chunk
                if len(buf) > 524288:
                    buf = buf[-65536:]
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        self._parse_client_input(json.loads(line.decode("utf-8")))
                    except (json.JSONDecodeError, ValueError, KeyError, TypeError):
                        pass
        except OSError:
            pass
        finally:
            with self._lock:
                if conn in self._clients:
                    self._clients.remove(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _broadcast_pose(self, payload: dict[str, Any]) -> None:
        raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        dead: list[socket.socket] = []
        with self._lock:
            clients = list(self._clients)
        for conn in clients:
            try:
                conn.sendall(raw)
            except (OSError, socket.timeout):
                dead.append(conn)
        if dead:
            with self._lock:
                for c in dead:
                    if c in self._clients:
                        self._clients.remove(c)
            for c in dead:
                try:
                    c.close()
                except OSError:
                    pass

    def run(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(4)
        hz = 60.0 if self.engine != "rl" else 30.0
        step_dt = 1.0 / hz
        print(f"[Ada {self.version}] Listening on tcp://{self.host}:{self.port} ({int(hz)} Hz {self.engine})")
        threading.Thread(target=self._accept_loop, args=(srv,), daemon=True).start()

        try:
            while self._running:
                t0 = time.perf_counter()
                try:
                    with self._lock:
                        sw_px, sh_px = self._screen_px
                        cx_px, cy_px = self._cursor_px
                        grab = self._grab_active
                        sck_active = self._sck_active
                        call_target = self._pending_call_target
                        self._pending_call_target = None
                        click_pos = self._pending_click_pos
                        self._pending_click_pos = None
                        tap_ada = self._pending_tap_ada
                        self._pending_tap_ada = False
                        scroll_y = self._pending_scroll_y
                        self._pending_scroll_y = 0.0
                        space_enter = self._pending_space_enter
                        self._pending_space_enter = None
                        ledges = list(self._ledges_m)
                        walls = list(self._walls_m)

                    sw_m, sh_m = sw_px / self.ppm, sh_px / self.ppm
                    cx_m, cz_m = cx_px / self.ppm, cy_px / self.ppm

                    if self.engine == "catalog":
                        self.fox3d.set_world(ledges, walls)
                        if not self._initial_dock_placed and ledges:
                            dock = next((l for l in ledges if l.kind == "dock"), ledges[0])
                            self.fox3d.snap_to_ledge(dock)
                            self._initial_dock_placed = True

                        if space_enter is not None:
                            self.director.on_space_changed(self.fox3d, space_enter, sw_m, sh_m, cursor_pos=(cx_m, cz_m))
                        if call_target is not None:
                            self.director.call_to_target(self.fox3d, call_target[0], call_target[1])
                        if tap_ada:
                            self.director.on_user_tap_ada(self.fox3d)
                        if click_pos is not None:
                            self.director.on_user_click(self.fox3d, click_pos[0], click_pos[1])
                        if abs(scroll_y) > 0.1:
                            self.director.on_user_scroll(self.fox3d, scroll_y, cx_m, cz_m)
                        self.fox3d.set_mouse_grab(grab, cx_m, cz_m)
                        cmd, poke = self.director.update(step_dt, self.fox3d, (cx_m, cz_m), grab, sw_m, sh_m)
                        if poke[0] != 0.0 or poke[1] != 0.0:
                            self.fox3d.apply_poke_impulse(poke[0], poke[1], startle=poke[2])
                        self.fox3d.step(step_dt, cmd, self.director.params, sw_m, sh_m)

                        pose = self.fox3d.get_render_pose()
                        pose["ppm"] = self.ppm
                        pose["expression"] = cmd.expression
                        pose["ear_mode"] = cmd.ear_mode
                        pose["micro_anim"] = cmd.micro_anim
                        pose["micro_phase"] = round(float(cmd.micro_phase), 3)
                        pose["blink"] = round(float(self.fox3d._blendshapes.get("eye_blink_l", 0.0)), 3)
                        if self.director.state == "EPISODE_EXEC" and self.director._episode_name:
                            st_label = f"{self.director.planner.mood}:{self.director._episode_name}"
                        elif self.director.state == "PARKOUR_TRAVEL":
                            st_label = f"{self.director.planner.mood}:TARGET({self.director._target_reason})"
                        else:
                            st_label = f"{self.director.planner.mood}:{self.director.state}"
                        pose["state"] = st_label
                        pose["affection"] = round(float(self.director.params.affection), 3)
                        pose["debug"] = self.fox3d.get_debug_state(
                            final_target=(self.director._final_x, self.director._final_z),
                            plan_pts=self.director.get_debug_plan_points(),
                            params=self.director.params,
                            sck_active=sck_active,
                            version=self.version,
                        )
                    elif self.engine == "procedural":
                        self.fox2d.set_world(ledges, walls)
                        self.fox2d.set_mouse_grab(grab, cx_m, cz_m)
                        cmd2, mood2, poke2 = self.mind2d.update(
                            step_dt, (self.fox2d.px, self.fox2d.pz), (self.fox2d.vx, self.fox2d.vz),
                            self.fox2d.grounded, self.fox2d.ledges, self.fox2d.walls, self.fox2d.standing_ledge,
                            (cx_m, cz_m), grab, sw_m, sh_m,
                        )
                        if poke2 != (0.0, 0.0):
                            self.fox2d.apply_poke_impulse(*poke2)
                        self.fox2d.step(step_dt, cmd2, sw_m, sh_m)
                        pose = self.fox2d.get_render_pose()
                        pose["ppm"] = self.ppm
                        pose["expression"] = mood2.expression
                        pose["ear_mode"] = mood2.ear_mode
                        pose["micro_anim"] = mood2.micro_anim
                        pose["micro_phase"] = round(float(mood2.micro_phase), 3)
                        pose["blink"] = round(float(mood2.blink), 3)
                        pose["state"] = mood2.state
                        pose["affection"] = round(float(mood2.affection), 3)
                        pose["debug"] = self.fox2d.get_debug_state(
                            (self.mind2d._final_x, self.mind2d._final_z),
                            self.mind2d.get_debug_plan_points(),
                            mood2.as_drives_dict(),
                            sck_active,
                            f"{self.version} (v0.5)",
                        )
                    else:
                        import numpy as np
                        import torch
                        from ada.sim.env import ACTION_DIM

                        px = float(self.env.data.qpos[self.env.root_qpos_idx[0]])
                        pz = float(self.env.data.qpos[self.env.root_qpos_idx[1]])
                        pitch = float(self.env.data.qpos[self.env.root_qpos_idx[3]])
                        vx = float(self.env.data.qvel[self.env.root_qvel_idx[0]])
                        vz = float(self.env.data.qvel[self.env.root_qvel_idx[1]])
                        self.env.set_mouse_grab(grab, cx_m, cz_m)
                        self.env.world.set_walls(walls)
                        standing = self.env.world.surface_ledge_under(px, self.env._min_paw_z())
                        cmd_rl, mood_rl, poke_rl = self.rl_brain.update(
                            step_dt, (px, pz), (vx, vz), pitch, ledges, standing, (cx_m, cz_m), grab, sw_m, sh_m, walls
                        )
                        self.env.command = cmd_rl
                        if poke_rl != (0.0, 0.0):
                            self.env.apply_poke_impulse(*poke_rl)
                        self.env.world.set_ledges(
                            ledges, self.env.data, px, self.env._min_all_body_z(), self.env._min_paw_z(), vz, cmd_rl.drop_through, grab
                        )
                        act = self.ac.act_deterministic(torch.from_numpy(self.obs).unsqueeze(0)).squeeze(0).numpy() if self.ac else np.zeros(ACTION_DIM, dtype=np.float32)
                        self.obs, _, _, _, _ = self.env.step(act, live_mode=True)
                        pose = self.env.get_render_pose()
                        pose["ppm"] = self.ppm
                        pose["expression"] = mood_rl.expression
                        pose["ear_mode"] = mood_rl.ear_mode
                        pose["micro_anim"] = mood_rl.micro_anim
                        pose["micro_phase"] = round(float(mood_rl.micro_phase), 3)
                        pose["blink"] = round(float(mood_rl.blink), 3)
                        pose["state"] = mood_rl.state
                        pose["affection"] = round(float(mood_rl.affection), 3)
                        dbg = self.env.get_debug_state(self.obs, act, (self.rl_brain._final_x, self.rl_brain._final_z), self.rl_brain.get_debug_plan_points())
                        dbg["sck_active"] = sck_active
                        dbg["version"] = f"{self.version} (RL)"
                        pose["debug"] = dbg

                    self._broadcast_pose(pose)
                except Exception:
                    traceback.print_exc(file=sys.stderr)
                    sys.stderr.flush()

                sleep_time = step_dt - (time.perf_counter() - t0)
                if sleep_time > 0.0005:
                    time.sleep(sleep_time)
        except KeyboardInterrupt:
            print(f"\n[Ada {self.version}] Shutting down.")
        finally:
            self._running = False
            srv.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Ada live desktop pet runtime server.")
    parser.add_argument("--engine", choices=["catalog", "procedural", "rl"], default="catalog")
    parser.add_argument("--ckpt", type=str, default="checkpoints/ada_v2_best.pt")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=47291)
    parser.add_argument("--ppm", type=float, default=PIXELS_PER_METER)
    args = parser.parse_args()
    AdaRuntimeServer(engine=args.engine, ckpt_path=args.ckpt, host=args.host, port=args.port, ppm=args.ppm).run()


if __name__ == "__main__":
    main()
