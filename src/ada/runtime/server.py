"""Ada v0.5.0-procedural-fox Live Runtime Server (60 Hz Procedural Soft-Body IK + Organic FoxKittenMind).

Also supports `--engine rl` to run the archived v0.4.0 MuJoCo + RL/AMP engine for side-by-side comparison.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import socket
import threading
import time
from typing import Any

from ada.procedural.fox_mind import FoxKittenMind
from ada.procedural.physics_fox import ProceduralFoxPhysics
from ada.sim.world import LedgeSurface, WallSurface

PIXELS_PER_METER = 285.0
ROOT_DIR = Path(__file__).resolve().parents[3]


def read_version() -> str:
    vf = ROOT_DIR / "VERSION"
    if vf.exists():
        return vf.read_text(encoding="utf-8").strip()
    return "v0.5.0-procedural-fox"


class AdaRuntimeServer:
    def __init__(
        self,
        engine: str = "procedural",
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
        self._ledges_m: list[LedgeSurface] = []
        self._walls_m: list[WallSurface] = []
        self._clients: list[socket.socket] = []
        self._running = True

        if self.engine == "procedural":
            self.fox = ProceduralFoxPhysics(start_x=2.6, start_z=0.55)
            self.mind = FoxKittenMind()
            self._initial_dock_placed = False
            print(f"[Ada {self.version}] Procedural 60 Hz IK + Organic FoxKittenMind ready (<1ms/step).")
        else:
            import numpy as np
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
                    print(f"[Ada {self.version}] RL mode loaded {ckpt_path}")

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
                LedgeSurface(
                    x_min=x,
                    x_max=x + w,
                    z_top=y,
                    vx=vx,
                    vz=vz,
                    kind=str(l.get("kind", "win_top")),
                    ledge_id=int(l.get("id", idx + 1)),
                )
            )

        walls: list[WallSurface] = []
        for idx, w in enumerate(raw_walls[:12]):
            wx = float(w["x"]) / ppm
            y1 = float(w["y1"]) / ppm
            y2 = float(w["y2"]) / ppm
            if y2 - y1 >= 0.22:
                walls.append(
                    WallSurface(
                        x=wx,
                        z_min=y1,
                        z_max=y2,
                        kind=str(w.get("kind", "ui_divider")),
                        wall_id=int(w.get("id", -7000 - idx)),
                    )
                )

        with self._lock:
            if screen and len(screen) == 2:
                self._screen_px = (max(400.0, float(screen[0])), max(300.0, float(screen[1])))
            if cursor and len(cursor) == 2:
                self._cursor_px = (float(cursor[0]), float(cursor[1]))
            self._grab_active = grab
            self._sck_active = sck_active
            self._ledges_m = ledges
            self._walls_m = walls

    def _client_reader(self, conn: socket.socket) -> None:
        buf = b""
        try:
            while self._running:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        self._parse_client_input(json.loads(line.decode("utf-8")))
                    except json.JSONDecodeError:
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
            print(f"[Ada {self.version}] Overlay client disconnected.")

    def _accept_loop(self, srv: socket.socket) -> None:
        while self._running:
            try:
                conn, addr = srv.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self._lock:
                    self._clients.append(conn)
                print(f"[Ada {self.version}] Overlay client connected from {addr}")
                threading.Thread(target=self._client_reader, args=(conn,), daemon=True).start()
            except OSError:
                break

    def _broadcast_pose(self, payload: dict[str, Any]) -> None:
        raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        dead: list[socket.socket] = []
        with self._lock:
            clients = list(self._clients)
        for conn in clients:
            try:
                conn.sendall(raw)
            except OSError:
                dead.append(conn)
        if dead:
            with self._lock:
                for c in dead:
                    if c in self._clients:
                        self._clients.remove(c)

    def run(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(4)
        hz = 60.0 if self.engine == "procedural" else 30.0
        step_dt = 1.0 / hz
        print(f"[Ada {self.version}] Listening on tcp://{self.host}:{self.port} ({int(hz)} Hz {self.engine})")
        threading.Thread(target=self._accept_loop, args=(srv,), daemon=True).start()

        try:
            while self._running:
                t0 = time.perf_counter()
                with self._lock:
                    sw_px, sh_px = self._screen_px
                    cx_px, cy_px = self._cursor_px
                    grab = self._grab_active
                    sck_active = self._sck_active
                    ledges = list(self._ledges_m)
                    walls = list(self._walls_m)

                sw_m = sw_px / self.ppm
                sh_m = sh_px / self.ppm
                cx_m = cx_px / self.ppm
                cz_m = cy_px / self.ppm

                if self.engine == "procedural":
                    self.fox.set_world(ledges, walls)
                    if not self._initial_dock_placed and ledges:
                        dock = next((l for l in ledges if l.kind == "dock"), ledges[0])
                        self.fox.px = 0.5 * (dock.x_min + dock.x_max)
                        self.fox.pz = dock.z_top + 0.142
                        self.fox.surface_z = dock.z_top
                        self.fox.standing_ledge = dock
                        self.fox.grounded = True
                        self.fox.vx = 0.0
                        self.fox.vz = 0.0
                        for k, p in self.fox._paws.items():
                            p.x = self.fox.px + (0.05 if "f" in k else -0.05)
                            p.z = dock.z_top
                        self._initial_dock_placed = True
                    self.fox.set_mouse_grab(grab, cx_m, cz_m)
                    cmd, mood, poke = self.mind.update(
                        dt=step_dt,
                        ada_pos=(self.fox.px, self.fox.pz),
                        ada_vel=(self.fox.vx, self.fox.vz),
                        grounded=self.fox.grounded,
                        ledges=self.fox.ledges,
                        walls=self.fox.walls,
                        standing_ledge=self.fox.standing_ledge,
                        cursor_pos=(cx_m, cz_m),
                        is_grabbed=grab,
                        screen_w=sw_m,
                        screen_h=sh_m,
                    )
                    if poke[0] != 0.0 or poke[1] != 0.0:
                        self.fox.apply_poke_impulse(poke[0], poke[1])
                    self.fox.step(step_dt, cmd, sw_m, sh_m)

                    pose = self.fox.get_render_pose()
                    pose["ppm"] = self.ppm
                    pose["expression"] = mood.expression
                    pose["ear_mode"] = mood.ear_mode
                    pose["micro_anim"] = mood.micro_anim
                    pose["micro_phase"] = round(float(mood.micro_phase), 3)
                    pose["blink"] = round(float(mood.blink), 3)
                    pose["state"] = mood.state
                    pose["affection"] = round(float(mood.affection), 3)
                    pose["debug"] = self.fox.get_debug_state(
                        final_target=(self.mind._final_x, self.mind._final_z),
                        plan_pts=self.mind.get_debug_plan_points(),
                        drives=mood.as_drives_dict(),
                        sck_active=sck_active,
                        version=self.version,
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
                    standing_ledge = self.env.world.surface_ledge_under(px, self.env._min_paw_z())
                    cmd_rl, mood_rl, poke_rl = self.rl_brain.update(
                        dt=step_dt,
                        ada_pos=(px, pz),
                        ada_vel=(vx, vz),
                        ada_pitch=pitch,
                        ledges=ledges,
                        standing_ledge=standing_ledge,
                        cursor_pos=(cx_m, cz_m),
                        is_grabbed=grab,
                        screen_w=sw_m,
                        screen_h=sh_m,
                        walls=walls,
                    )
                    self.env.command = cmd_rl
                    if poke_rl[0] != 0.0 or poke_rl[1] != 0.0:
                        self.env.apply_poke_impulse(poke_rl[0], poke_rl[1])
                    self.env.world.set_ledges(
                        ledges, self.env.data, px, self.env._min_all_body_z(), self.env._min_paw_z(), vz, cmd_rl.drop_through, grab
                    )
                    if self.ac is not None:
                        with torch.no_grad():
                            act = self.ac.act_deterministic(torch.from_numpy(self.obs).unsqueeze(0)).squeeze(0).numpy()
                    else:
                        act = np.zeros(ACTION_DIM, dtype=np.float32)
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
                    dbg = self.env.get_debug_state(
                        obs=self.obs,
                        action=act,
                        final_target=(self.rl_brain._final_x, self.rl_brain._final_z),
                        plan_pts=self.rl_brain.get_debug_plan_points(),
                    )
                    dbg["sck_active"] = sck_active
                    dbg["version"] = f"{self.version} (RL)"
                    pose["debug"] = dbg

                self._broadcast_pose(pose)

                elapsed = time.perf_counter() - t0
                sleep_time = step_dt - elapsed
                if sleep_time > 0.0005:
                    time.sleep(sleep_time)
        except KeyboardInterrupt:
            print(f"\n[Ada {self.version}] Shutting down.")
        finally:
            self._running = False
            srv.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Ada live desktop pet runtime server.")
    parser.add_argument("--engine", choices=["procedural", "rl"], default="procedural")
    parser.add_argument("--ckpt", type=str, default="checkpoints/ada_v2_best.pt")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=47291)
    parser.add_argument("--ppm", type=float, default=PIXELS_PER_METER)
    args = parser.parse_args()
    AdaRuntimeServer(engine=args.engine, ckpt_path=args.ckpt, host=args.host, port=args.port, ppm=args.ppm).run()


if __name__ == "__main__":
    main()
