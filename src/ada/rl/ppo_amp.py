"""Ada v2: Multi-Core Mixed-Terrain Skill-Conditioned PPO + AMP Trainer.

Eliminates RunningMeanStd sensor explosion and lvl-0 starvation:
- Observations are analytically fixed-scale in [-1, +1] (zero variance collapse on unseen windows).
- 12 parallel MuJoCo workers cover ALL 4 roles simultaneously from step 0:
    3x expressive (IDLE/SIT/LOAF/STRETCH)
    3x locomotion (TROT/BOUND L&R)
    4x multi_ledge (Dock + window tops/toolbars, 4-phase POUNCE, drops, moving shelves)
    2x toss_recover (mid-air upside-down drops & pushes -> cat righting)
- AMP Discriminator is conditioned on `skill_onehot` (80-D), eliminating cross-skill conflict.
"""

from __future__ import annotations

from dataclasses import dataclass
import multiprocessing as mp
from multiprocessing.connection import Connection
from pathlib import Path
import time
from typing import Any

import numpy as np
import torch
import torch.nn as nn

from ada.motion.reference import AMP_TRANS_DIM, ReferenceMotionLibrary
from ada.rl.networks import AMPDiscriminator, ActorCritic
from ada.sim.env import ACTION_DIM, DEFAULT_XML_PATH, AdaEnv

DEFAULT_ROLES: tuple[str, ...] = (
    "expressive", "expressive", "expressive",
    "locomotion", "locomotion", "locomotion",
    "multi_ledge", "multi_ledge", "multi_ledge", "multi_ledge",
    "toss_recover", "toss_recover",
)


def _worker_loop(conn: Connection, seed: int, role: str, domain_rand: bool) -> None:
    env = AdaEnv(worker_role=role, domain_rand=domain_rand, seed=seed)
    while True:
        cmd, payload = conn.recv()
        if cmd == "reset":
            obs, info = env.reset()
            conn.send((obs, info))
        elif cmd == "step":
            obs, rew, term, trunc, info = env.step(payload)
            if term or trunc:
                next_obs, _ = env.reset()
                conn.send((next_obs, rew, term, trunc, info))
            else:
                conn.send((obs, rew, term, trunc, info))
        elif cmd == "get_obs_dim":
            conn.send(env.obs_dim)
        elif cmd == "close":
            conn.close()
            break


class ParallelMixedAdaEnv:
    """Pipe-based 12-worker mixed-terrain MuJoCo pool for Apple Silicon."""

    def __init__(self, num_envs: int = 12, domain_rand: bool = True, seed: int = 0) -> None:
        self.num_envs = num_envs
        ctx = mp.get_context("spawn")
        self.parent_conns: list[Connection] = []
        self.procs: list[mp.Process] = []
        self.roles: list[str] = [DEFAULT_ROLES[i % len(DEFAULT_ROLES)] for i in range(num_envs)]

        for i in range(num_envs):
            p_conn, c_conn = ctx.Pipe()
            p = ctx.Process(
                target=_worker_loop,
                args=(c_conn, seed + 1000 * i, self.roles[i], domain_rand),
                daemon=True,
            )
            p.start()
            c_conn.close()
            self.parent_conns.append(p_conn)
            self.procs.append(p)

        self.parent_conns[0].send(("get_obs_dim", None))
        self.obs_dim = int(self.parent_conns[0].recv())

    def reset(self) -> np.ndarray:
        for conn in self.parent_conns:
            conn.send(("reset", None))
        return np.stack([conn.recv()[0] for conn in self.parent_conns], axis=0)

    def step(self, actions: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
        for conn, act in zip(self.parent_conns, actions):
            conn.send(("step", act))
        results = [conn.recv() for conn in self.parent_conns]
        obs = np.stack([r[0] for r in results], axis=0)
        rew = np.array([r[1] for r in results], dtype=np.float32)
        term = np.array([r[2] for r in results], dtype=np.bool_)
        trunc = np.array([r[3] for r in results], dtype=np.bool_)
        infos = [r[4] for r in results]
        return obs, rew, term, trunc, infos

    def close(self) -> None:
        for conn in self.parent_conns:
            try:
                conn.send(("close", None))
                conn.close()
            except Exception:
                pass
        for p in self.procs:
            p.join(timeout=2.0)


@dataclass
class TrainConfig:
    total_steps: int = 2_400_000
    num_envs: int = 12
    rollout_steps: int = 256
    lr: float = 3e-4
    disc_lr: float = 8e-5
    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip_coef: float = 0.2
    ent_coef: float = 0.0
    vf_coef: float = 0.5
    max_grad_norm: float = 0.5
    ppo_epochs: int = 6
    minibatch_size: int = 512
    disc_epochs: int = 1
    disc_batch_size: int = 256
    disc_gp_weight: float = 10.0
    disc_input_noise: float = 0.06
    task_reward_weight: float = 0.68
    style_reward_weight: float = 0.32
    domain_rand: bool = True
    seed: int = 42
    save_dir: str = "checkpoints"
    log_interval: int = 25


class AMPReplayBuffer:
    def __init__(self, capacity: int, dim: int) -> None:
        self.capacity = capacity
        self.buf = np.zeros((capacity, dim), dtype=np.float32)
        self.ptr = 0
        self.size = 0

    def add(self, batch: np.ndarray) -> None:
        n = batch.shape[0]
        if n >= self.capacity:
            self.buf[:] = batch[-self.capacity :]
            self.ptr = 0
            self.size = self.capacity
            return
        end = self.ptr + n
        if end <= self.capacity:
            self.buf[self.ptr : end] = batch
        else:
            first = self.capacity - self.ptr
            self.buf[self.ptr :] = batch[:first]
            self.buf[: end - self.capacity] = batch[first:]
        self.ptr = end % self.capacity
        self.size = min(self.capacity, self.size + n)

    def sample(self, batch_size: int, rng: np.random.Generator) -> np.ndarray:
        idx = rng.integers(0, self.size, size=batch_size)
        return self.buf[idx]


class PPOAMPTrainer:
    """Mixed-terrain Skill-Conditioned PPO + AMP trainer with fixed-scale observations."""

    def __init__(self, cfg: TrainConfig) -> None:
        self.cfg = cfg
        torch.manual_seed(cfg.seed)
        np.random.seed(cfg.seed)
        torch.set_num_threads(4)
        self.device = torch.device("cpu")
        self.rng = np.random.default_rng(cfg.seed)

        self.save_dir = Path(cfg.save_dir)
        self.save_dir.mkdir(parents=True, exist_ok=True)

        self.ref_lib = ReferenceMotionLibrary(DEFAULT_XML_PATH)
        self.envs = ParallelMixedAdaEnv(num_envs=cfg.num_envs, domain_rand=cfg.domain_rand, seed=cfg.seed)
        self.obs_dim = self.envs.obs_dim
        self.act_dim = ACTION_DIM
        self.amp_trans_dim = AMP_TRANS_DIM

        self.ac = ActorCritic(self.obs_dim, self.act_dim).to(self.device)
        self.disc = AMPDiscriminator(self.amp_trans_dim).to(self.device)
        self.opt_ac = torch.optim.Adam(self.ac.parameters(), lr=cfg.lr, eps=1e-5)
        self.opt_disc = torch.optim.Adam(self.disc.parameters(), lr=cfg.disc_lr, eps=1e-5)

        self.amp_buf = AMPReplayBuffer(capacity=65536, dim=self.amp_trans_dim)
        self.total_steps = 0
        self.best_score = -1e9

    def save_checkpoint(self, path: Path) -> None:
        torch.save(
            {
                "version": 2,
                "obs_scaling": "fixed",
                "obs_dim": self.obs_dim,
                "act_dim": self.act_dim,
                "amp_trans_dim": self.amp_trans_dim,
                "actor_critic": self.ac.state_dict(),
                "discriminator": self.disc.state_dict(),
                "total_steps": self.total_steps,
            },
            path,
        )

    def load_checkpoint(self, path: Path) -> None:
        ckpt = torch.load(path, map_location=self.device, weights_only=False)
        self.ac.load_state_dict(ckpt["actor_critic"])
        if "discriminator" in ckpt:
            self.disc.load_state_dict(ckpt["discriminator"])
        self.total_steps = int(ckpt.get("total_steps", 0))

    def _update_discriminator(self) -> tuple[float, float, float]:
        cfg = self.cfg
        if self.amp_buf.size < cfg.disc_batch_size:
            return 0.0, 0.0, 0.0

        loss_acc, exp_acc, agt_acc = 0.0, 0.0, 0.0
        for _ in range(cfg.disc_epochs):
            exp_np = self.ref_lib.sample(cfg.disc_batch_size, self.rng)
            agt_np = self.amp_buf.sample(cfg.disc_batch_size, self.rng)

            if cfg.disc_input_noise > 0.0:
                # Only add noise to kinematic state features (keep 8-dim skill_onehot crisp!)
                noise_e = np.zeros_like(exp_np)
                noise_a = np.zeros_like(agt_np)
                noise_e[:, :-8] = self.rng.normal(0.0, cfg.disc_input_noise, size=(exp_np.shape[0], exp_np.shape[1] - 8))
                noise_a[:, :-8] = self.rng.normal(0.0, cfg.disc_input_noise, size=(agt_np.shape[0], agt_np.shape[1] - 8))
                exp_np = exp_np + noise_e
                agt_np = agt_np + noise_a

            exp_t = torch.from_numpy(exp_np).to(self.device).requires_grad_(True)
            agt_t = torch.from_numpy(agt_np).to(self.device)

            d_exp = self.disc(exp_t)
            d_agt = self.disc(agt_t)
            loss_exp = 0.5 * torch.mean((d_exp - 1.0) ** 2)
            loss_agt = 0.5 * torch.mean((d_agt + 1.0) ** 2)

            grad = torch.autograd.grad(
                outputs=d_exp.sum(), inputs=exp_t, create_graph=True, retain_graph=True
            )[0]
            gp = 0.5 * cfg.disc_gp_weight * torch.mean(torch.sum(grad ** 2, dim=-1))

            loss = loss_exp + loss_agt + gp
            self.opt_disc.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(self.disc.parameters(), 1.0)
            self.opt_disc.step()

            loss_acc += float(loss.item())
            exp_acc += float(d_exp.mean().item())
            agt_acc += float(d_agt.mean().item())

        n = float(cfg.disc_epochs)
        return loss_acc / n, exp_acc / n, agt_acc / n

    def train(self) -> Path:
        cfg = self.cfg
        steps_per_update = cfg.num_envs * cfg.rollout_steps
        num_updates = max(1, cfg.total_steps // steps_per_update)

        obs = self.envs.reset()
        T, N = cfg.rollout_steps, cfg.num_envs
        buf_obs = np.zeros((T, N, self.obs_dim), dtype=np.float32)
        buf_act = np.zeros((T, N, self.act_dim), dtype=np.float32)
        buf_logp = np.zeros((T, N), dtype=np.float32)
        buf_val = np.zeros((T, N), dtype=np.float32)
        buf_rew = np.zeros((T, N), dtype=np.float32)
        buf_done = np.zeros((T, N), dtype=np.float32)
        buf_amp = np.zeros((T, N, self.amp_trans_dim), dtype=np.float32)

        t_start = time.perf_counter()
        best_path = self.save_dir / "ada_v2_best.pt"
        latest_path = self.save_dir / "ada_v2_latest.pt"

        print(f"Starting Ada v2 Mixed-Terrain Skill-AMP training: {N} workers ({', '.join(sorted(set(self.envs.roles)))})")

        try:
            for update in range(1, num_updates + 1):
                frac = max(0.2, 1.0 - (update - 1) / max(1, num_updates))
                self.opt_ac.param_groups[0]["lr"] = cfg.lr * frac

                task_rew_sum = 0.0
                success_sum = 0.0

                for t in range(T):
                    buf_obs[t] = obs
                    with torch.no_grad():
                        obs_t = torch.from_numpy(obs).to(self.device)
                        act_t, logp_t, _, val_t = self.ac.get_action_and_value(obs_t)

                    act_np = act_t.cpu().numpy()
                    buf_act[t] = act_np
                    buf_logp[t] = logp_t.cpu().numpy()
                    buf_val[t] = val_t.cpu().numpy()

                    next_obs, task_rew, term, trunc, infos = self.envs.step(act_np)
                    buf_amp[t] = np.stack([inf["amp_transition"] for inf in infos], axis=0)
                    buf_rew[t] = task_rew
                    buf_done[t] = np.logical_or(term, trunc).astype(np.float32)

                    task_rew_sum += float(np.mean(task_rew))
                    success_sum += float(np.mean([1.0 if inf["success"] else 0.0 for inf in infos]))
                    obs = next_obs

                self.total_steps += steps_per_update

                flat_amp = buf_amp.reshape(-1, self.amp_trans_dim)
                self.amp_buf.add(flat_amp)

                with torch.no_grad():
                    style_rew = self.disc.style_reward(torch.from_numpy(flat_amp).to(self.device)).cpu().numpy().reshape(T, N)

                total_rew = cfg.task_reward_weight * buf_rew + cfg.style_reward_weight * style_rew

                with torch.no_grad():
                    last_val = self.ac.get_value(torch.from_numpy(obs).to(self.device)).cpu().numpy()

                adv = np.zeros((T, N), dtype=np.float32)
                last_gae = np.zeros(N, dtype=np.float32)
                for t in reversed(range(T)):
                    next_nonterminal = 1.0 - buf_done[t]
                    next_values = last_val if t == T - 1 else buf_val[t + 1]
                    delta = total_rew[t] + cfg.gamma * next_values * next_nonterminal - buf_val[t]
                    last_gae = delta + cfg.gamma * cfg.gae_lambda * next_nonterminal * last_gae
                    adv[t] = last_gae
                ret = adv + buf_val

                b_obs = torch.from_numpy(buf_obs.reshape(-1, self.obs_dim)).to(self.device)
                b_act = torch.from_numpy(buf_act.reshape(-1, self.act_dim)).to(self.device)
                b_logp = torch.from_numpy(buf_logp.reshape(-1)).to(self.device)
                b_adv = torch.from_numpy(adv.reshape(-1)).to(self.device)
                b_ret = torch.from_numpy(ret.reshape(-1)).to(self.device)
                b_adv = (b_adv - b_adv.mean()) / (b_adv.std() + 1e-8)

                batch_size = T * N
                inds = np.arange(batch_size)
                ent_val = 0.0
                n_mb = 0

                for _ in range(cfg.ppo_epochs):
                    self.rng.shuffle(inds)
                    for start in range(0, batch_size, cfg.minibatch_size):
                        mb = inds[start : start + cfg.minibatch_size]
                        _, new_logp, entropy, new_val = self.ac.get_action_and_value(b_obs[mb], b_act[mb])
                        ratio = torch.exp(new_logp - b_logp[mb])
                        pg1 = -b_adv[mb] * ratio
                        pg2 = -b_adv[mb] * torch.clamp(ratio, 1.0 - cfg.clip_coef, 1.0 + cfg.clip_coef)
                        pg_loss = torch.max(pg1, pg2).mean()
                        v_loss = 0.5 * torch.mean((new_val - b_ret[mb]) ** 2)
                        loss = pg_loss + cfg.vf_coef * v_loss - cfg.ent_coef * entropy.mean()

                        self.opt_ac.zero_grad()
                        loss.backward()
                        nn.utils.clip_grad_norm_(self.ac.parameters(), cfg.max_grad_norm)
                        self.opt_ac.step()
                        ent_val += float(entropy.mean().item())
                        n_mb += 1

                _, d_exp, d_agt = self._update_discriminator()

                mean_task = task_rew_sum / T
                mean_style = float(np.mean(style_rew))
                mean_total = float(np.mean(total_rew))
                mean_succ = success_sum / T

                if mean_total > self.best_score:
                    self.best_score = mean_total
                    self.save_checkpoint(best_path)

                if update % cfg.log_interval == 0 or update == num_updates:
                    elapsed = time.perf_counter() - t_start
                    sps = self.total_steps / max(elapsed, 1e-6)
                    self.save_checkpoint(latest_path)
                    print(
                        f"upd {update:4d}/{num_updates} | steps {self.total_steps:9,d} | "
                        f"sps {sps:6,.0f} | r_tot {mean_total:+.3f} (task {mean_task:+.3f}, amp {mean_style:.3f}) | "
                        f"succ {mean_succ*100:4.1f}% | D({d_exp:+.2f}/{d_agt:+.2f}) | ent {ent_val/max(1,n_mb):.2f}"
                    )
        finally:
            self.save_checkpoint(latest_path)
            self.envs.close()

        return best_path if best_path.exists() else latest_path
