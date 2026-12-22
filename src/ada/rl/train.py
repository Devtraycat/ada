"""CLI entrypoint for training Ada v2 and rendering the 6-skill visual showcase MP4."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np
import torch

from ada.motion.cpg import (
    SKILL_BOUND,
    SKILL_IDLE,
    SKILL_LOAF,
    SKILL_POUNCE,
    SKILL_RECOVER,
    SKILL_SIT,
    SKILL_STRETCH,
    SKILL_TROT,
)
from ada.rl.networks import ActorCritic
from ada.rl.ppo_amp import PPOAMPTrainer, TrainConfig
from ada.sim.env import AdaEnv, PetCommand
from ada.sim.world import LedgeSurface


def render_showcase_video(
    ckpt_path: str | Path,
    out_mp4: str | Path,
    width: int = 640,
    height: int = 368,
) -> Path:
    """Render a multi-scene 6-skill visual verification showcase:
    1. IDLE -> SIT -> LOAF -> WAKE_STRETCH
    2. TROT RIGHT -> TROT LEFT -> BOUND
    3. 4-Phase Ballistic POUNCE from Dock onto upper window ledge -> DROP_THROUGH
    4. Mid-air Upside-Down Toss -> Cat Vestibular Righting -> Clean 4-paw landing!
    """
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    ac = ActorCritic(ckpt["obs_dim"], ckpt["act_dim"])
    ac.load_state_dict(ckpt["actor_critic"])
    ac.eval()

    env = AdaEnv(worker_role="multi_ledge", domain_rand=False, max_steps=1000, seed=123)
    demo_ledges = [
        LedgeSurface(x_min=-1.3, x_max=1.3, z_top=0.16, kind="dock", ledge_id=1),
        LedgeSurface(x_min=0.30, x_max=1.60, z_top=0.46, kind="win_top", ledge_id=2),
        LedgeSurface(x_min=-1.60, x_max=-0.30, z_top=0.40, kind="win_toolbar", ledge_id=3),
    ]
    obs, _ = env.reset(ledges=demo_ledges, toss_start=False)
    renderer = mujoco.Renderer(env.model, height=height, width=width)
    frames: list[np.ndarray] = []

    def step_and_capture(cmd: PetCommand, n_steps: int) -> None:
        nonlocal obs
        env.command = cmd
        for _ in range(n_steps):
            with torch.no_grad():
                act = ac.act_deterministic(torch.from_numpy(obs).unsqueeze(0)).squeeze(0).numpy()
            obs, _, _, _, _ = env.step(act, live_mode=True)
            renderer.update_scene(env.data, camera="track_cam")
            frames.append(renderer.render())

    # Scene 1: Expressive idle -> sit -> loaf -> wake stretch
    step_and_capture(PetCommand(skill_id=SKILL_IDLE, target_vx=0.0, look_x=0.6, look_z=0.4), 30)
    step_and_capture(PetCommand(skill_id=SKILL_SIT, target_vx=0.0, look_x=0.5, look_z=0.45), 35)
    step_and_capture(PetCommand(skill_id=SKILL_LOAF, target_vx=0.0, look_x=0.3, look_z=0.2), 35)
    step_and_capture(PetCommand(skill_id=SKILL_STRETCH, target_vx=0.0, stretch_progress=0.0, look_x=0.6, look_z=0.25), 30)

    # Scene 2: Trot right -> 4-Phase Ballistic Pounce onto upper window ledge (z=0.46m)!
    step_and_capture(PetCommand(skill_id=SKILL_TROT, target_vx=0.60, goal_x=0.25, goal_z=0.30, look_x=0.6, look_z=0.5), 25)
    step_and_capture(
        PetCommand(
            skill_id=SKILL_POUNCE, target_vx=0.40, pounce_trigger=True,
            pounce_target_x=0.75, pounce_target_z=0.46, goal_x=0.75, goal_z=0.60, look_x=0.75, look_z=0.52,
        ),
        45,
    )
    # Sit proudly on upper window ledge!
    step_and_capture(PetCommand(skill_id=SKILL_SIT, target_vx=0.0, look_x=0.4, look_z=0.65), 30)

    # Scene 3: Trot left + drop through onto Dock, then energetic bound left
    step_and_capture(PetCommand(skill_id=SKILL_TROT, target_vx=-0.65, drop_through=True, look_x=-0.5, look_z=0.3), 30)
    step_and_capture(PetCommand(skill_id=SKILL_BOUND, target_vx=-1.05, look_x=-1.4, look_z=0.35), 40)

    # Scene 4: Mid-air Upside-Down Toss -> Cat Righting Reflex -> Clean 4-paw landing!
    env.data.qpos[env.root_qpos_idx[0]] = 0.0
    env.data.qpos[env.root_qpos_idx[1]] = 0.72
    env.data.qpos[env.root_qpos_idx[3]] = math.pi
    env.data.qvel[env.root_qvel_idx[0]] = 0.45
    env.data.qvel[env.root_qvel_idx[1]] = 0.35
    env.data.qvel[env.root_qvel_idx[3]] = 1.8
    mujoco.mj_forward(env.model, env.data)
    env.world.reset_latches()
    obs = env._get_obs()
    step_and_capture(PetCommand(skill_id=SKILL_RECOVER, target_vx=0.0, look_x=0.4, look_z=0.3), 40)
    step_and_capture(PetCommand(skill_id=SKILL_SIT, target_vx=0.0, look_x=0.4, look_z=0.4), 25)

    renderer.close()
    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    imageio.mimsave(str(out_path), frames, fps=30)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Ada v2 (Mixed-Terrain Skill-AMP + PMTG PPO).")
    parser.add_argument("--total-steps", type=int, default=2_400_000)
    parser.add_argument("--num-envs", type=int, default=12)
    parser.add_argument("--save-dir", type=str, default="checkpoints")
    parser.add_argument("--resume", type=str, default="")
    parser.add_argument("--log-interval", type=int, default=25)
    parser.add_argument("--render-eval", type=str, default="checkpoints/eval_showcase.mp4")
    args = parser.parse_args()

    cfg = TrainConfig(
        total_steps=args.total_steps,
        num_envs=args.num_envs,
        save_dir=args.save_dir,
        log_interval=args.log_interval,
    )
    trainer = PPOAMPTrainer(cfg)
    if args.resume:
        trainer.load_checkpoint(Path(args.resume))
        print(f"Resumed from {args.resume} (step={trainer.total_steps:,})")

    best_ckpt = trainer.train()
    print(f"Training complete! Best checkpoint: {best_ckpt}")

    if args.render_eval:
        out = render_showcase_video(best_ckpt, args.render_eval)
        print(f"Rendered 6-skill showcase video: {out}")


if __name__ == "__main__":
    main()
