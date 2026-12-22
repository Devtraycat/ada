"""Ada v2 Live Runtime Server (240 Hz MuJoCo + 30 Hz Fixed-Scale RL + 12-State PetBrain)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import socket
import threading
import time
from typing import Any

import numpy as np
import torch

from ada.brain.pet_brain import PetBrain
from ada.rl.networks import ActorCritic
from ada.sim.env import ACTION_DIM, AdaEnv
from ada.sim.world import LedgeSurface, WallSurface

# Calibrated for compact chibi fox (~0.35m ear-tip height * 285 ≈ ~100-125 pt on screen!)
PIXELS_PER_METER = 285.0


class AdaRuntimeServer:
    def __init__(
        self,
        ckpt_path: str | Path | None = None,
        host: str = "127.0.0.1",
        port: int = 47291,
        ppm: float = PIXELS_PER_METER,
    ) -> None:
        self.host = host
        self.port = port
        self.ppm = ppm

        self.env = AdaEnv(worker_role="multi_ledge", domain_rand=False, max_steps=10**9, seed=1)
        self.obs, _ = self.env.reset(ledges=[], toss_start=False)
        self.env.data.qpos[self.env.root_qpos_idx[0]] = 2.6
        self.env.data.qpos[self.env.root_qpos_idx[1]] = 0.45

        self.brain = PetBrain()

        self.ac: ActorCritic | None = None
        if ckpt_path is not None and Path(ckpt_path).exists():
            ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
            if (
                ckpt.get("version") == 2
                and ckpt.get("obs_dim") == self.env.obs_dim
                and ckpt.get("act_dim") == self.env.action_dim
            ):
                self.ac = ActorCritic(ckpt["obs_dim"], ckpt["act_dim"])
                self.ac.load_state_dict(ckpt["actor_critic"])
                self.ac.eval()
                print(f"[AdaRuntime v3] Loaded fixed-scale policy from {ckpt_path} (steps={ckpt.get('total_steps', '?'):,})")
            else:
                print("[AdaRuntime v2] Checkpoint version/shape mismatch; running clean 8-skill CPG baseline.")
        else:
            print("[AdaRuntime v2] No checkpoint found; running clean 8-skill CPG baseline.")

        self._lock = threading.Lock()
        self._screen_px = (1512.0, 982.0)
        self._cursor_px = (756.0, 491.0)
        self._grab_active = False
        self._ledges_m: list[LedgeSurface] = []
        self._walls_m: list[WallSurface] = []
        self._clients: list[socket.socket] = []
        self._running = True

    def _parse_client_input(self, msg: dict[str, Any]) -> None:
        ppm = self.ppm
        screen = msg.get("screen")
        cursor = msg.get("cursor")
        grab = bool(msg.get("grab", False))
        raw_ledges = msg.get("ledges", [])
        raw_walls = msg.get("walls", [])

        ledges: list[LedgeSurface] = []
        for idx, l in enumerate(raw_ledges[:20]):
            x = float(l["x"]) / ppm
            y = float(l["y"]) / ppm
            w = float(l["w"]) / ppm
            vx = float(l.get("vx", 0.0)) / ppm
            vz = float(l.get("vz", 0.0)) / ppm
            ledges.append(
                LedgeSurface(
                    x_min=x,
                    x_max=x + w,
                    z_top=y,
                    vx=float(np.clip(vx, -2.5, 2.5)),
                    vz=float(np.clip(vz, -2.5, 2.5)),
                    kind=str(l.get("kind", "win_top")),
                    ledge_id=int(l.get("id", idx + 1)),
                )
            )

        walls: list[WallSurface] = []
        for idx, w in enumerate(raw_walls[:12]):
            wx = float(w["x"]) / ppm
            y1 = float(w["y1"]) / ppm
            y2 = float(w["y2"]) / ppm
            if y2 - y1 >= 0.25:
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
            print("[AdaRuntime v2] Overlay client disconnected.")

    def _accept_loop(self, srv: socket.socket) -> None:
        while self._running:
            try:
                conn, addr = srv.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self._lock:
                    self._clients.append(conn)
                print(f"[AdaRuntime v2] Overlay client connected from {addr}")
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
        print(f"[AdaRuntime v3] Listening on tcp://{self.host}:{self.port} (30 Hz policy / 240 Hz MuJoCo)")
        threading.Thread(target=self._accept_loop, args=(srv,), daemon=True).start()

        step_dt = 1.0 / 30.0
        try:
            while self._running:
                t0 = time.perf_counter()

                with self._lock:
                    sw_px, sh_px = self._screen_px
                    cx_px, cy_px = self._cursor_px
                    grab = self._grab_active
                    ledges = list(self._ledges_m)
                    walls = list(self._walls_m)

                sw_m = sw_px / self.ppm
                sh_m = sh_px / self.ppm
                cx_m = cx_px / self.ppm
                cz_m = cy_px / self.ppm

                px = float(self.env.data.qpos[self.env.root_qpos_idx[0]])
                pz = float(self.env.data.qpos[self.env.root_qpos_idx[1]])
                pitch = float(self.env.data.qpos[self.env.root_qpos_idx[3]])
                vx = float(self.env.data.qvel[self.env.root_qvel_idx[0]])
                vz = float(self.env.data.qvel[self.env.root_qvel_idx[1]])

                # Soft screen boundaries
                if px < 0.14:
                    self.env.data.qpos[self.env.root_qpos_idx[0]] = 0.14
                    self.env.data.qvel[self.env.root_qvel_idx[0]] = abs(vx) * 0.35
                elif px > sw_m - 0.14:
                    self.env.data.qpos[self.env.root_qpos_idx[0]] = sw_m - 0.14
                    self.env.data.qvel[self.env.root_qvel_idx[0]] = -abs(vx) * 0.35
                if pz > sh_m - 0.20:
                    self.env.data.qpos[self.env.root_qpos_idx[1]] = sh_m - 0.20
                    self.env.data.qvel[self.env.root_qvel_idx[1]] = -abs(vz) * 0.25

                self.env.set_mouse_grab(grab, cx_m, cz_m)
                self.env.world.set_walls(walls)
                standing_ledge = self.env.world.surface_ledge_under(px, self.env._min_paw_z())

                cmd, mood, poke = self.brain.update(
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
                self.env.command = cmd
                if poke[0] != 0.0 or poke[1] != 0.0:
                    self.env.apply_poke_impulse(poke[0], poke[1])

                # Stateful one-way ledges sync (immediately releases latches if grabbed or dropping!)
                self.env.world.set_ledges(
                    ledges,
                    self.env.data,
                    body_x=px,
                    min_all_z=self.env._min_all_body_z(),
                    min_paw_z=self.env._min_paw_z(),
                    body_vz=vz,
                    drop_through=cmd.drop_through,
                    is_grabbed=grab,
                )

                if self.ac is not None:
                    with torch.no_grad():
                        act = self.ac.act_deterministic(torch.from_numpy(self.obs).unsqueeze(0)).squeeze(0).numpy()
                else:
                    act = np.zeros(ACTION_DIM, dtype=np.float32)

                self.obs, _, _, _, _ = self.env.step(act, live_mode=True)

                pose = self.env.get_render_pose()
                pose["ppm"] = self.ppm
                pose["expression"] = mood.expression
                pose["ear_mode"] = mood.ear_mode
                pose["micro_anim"] = mood.micro_anim
                pose["micro_phase"] = round(float(mood.micro_phase), 3)
                pose["blink"] = round(float(mood.blink), 3)
                pose["state"] = mood.state
                pose["affection"] = round(float(mood.affection), 3)
                pose["debug"] = self.env.get_debug_state(
                    obs=self.obs,
                    action=act,
                    final_target=(self.brain._final_x, self.brain._final_z),
                    plan_pts=self.brain.get_debug_plan_points(),
                )
                self._broadcast_pose(pose)

                elapsed = time.perf_counter() - t0
                sleep_time = step_dt - elapsed
                if sleep_time > 0.0005:
                    time.sleep(sleep_time)
        except KeyboardInterrupt:
            print("\n[AdaRuntime v2] Shutting down.")
        finally:
            self._running = False
            srv.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Ada v2 live desktop physics + RL runtime server.")
    parser.add_argument("--ckpt", type=str, default="checkpoints/ada_v2_best.pt")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=47291)
    parser.add_argument("--ppm", type=float, default=PIXELS_PER_METER)
    args = parser.parse_args()
    AdaRuntimeServer(ckpt_path=args.ckpt, host=args.host, port=args.port, ppm=args.ppm).run()


if __name__ == "__main__":
    main()
