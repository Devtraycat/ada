"""Neural network modules for Ada: Actor-Critic, AMP Discriminator, and RunningMeanStd."""

from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Normal


class RunningMeanStd:
    """Welford online running mean/variance normalizer (serialized with policy weights)."""

    def __init__(self, shape: int, eps: float = 1e-4) -> None:
        self.mean = np.zeros(shape, dtype=np.float64)
        self.var = np.ones(shape, dtype=np.float64)
        self.count = eps

    def update(self, x: np.ndarray) -> None:
        x = np.asarray(x, dtype=np.float64)
        if x.ndim == 1:
            x = x[None, :]
        batch_mean = np.mean(x, axis=0)
        batch_var = np.var(x, axis=0)
        batch_count = x.shape[0]
        self._update_from_moments(batch_mean, batch_var, batch_count)

    def _update_from_moments(self, batch_mean: np.ndarray, batch_var: np.ndarray, batch_count: int) -> None:
        delta = batch_mean - self.mean
        tot_count = self.count + batch_count
        new_mean = self.mean + delta * batch_count / tot_count
        m_a = self.var * self.count
        m_b = batch_var * batch_count
        m2 = m_a + m_b + np.square(delta) * self.count * batch_count / tot_count
        self.mean = new_mean
        self.var = m2 / tot_count
        self.count = tot_count

    def normalize(self, x: np.ndarray, clip: float = 8.0) -> np.ndarray:
        norm = (x - self.mean.astype(np.float32)) / np.sqrt(self.var.astype(np.float32) + 1e-8)
        return np.clip(norm, -clip, clip).astype(np.float32)

    def state_dict(self) -> dict[str, object]:
        return {"mean": self.mean.copy(), "var": self.var.copy(), "count": float(self.count)}

    def load_state_dict(self, state: dict[str, object]) -> None:
        self.mean = np.asarray(state["mean"], dtype=np.float64)
        self.var = np.asarray(state["var"], dtype=np.float64)
        self.count = float(state["count"])


def _ortho_init(layer: nn.Linear, gain: float = math.sqrt(2.0)) -> nn.Linear:
    nn.init.orthogonal_(layer.weight, gain=gain)
    nn.init.constant_(layer.bias, 0.0)
    return layer


class ActorCritic(nn.Module):
    """High-capacity LayerNorm + SiLU Actor [512, 256] & Critic [512, 256] for agile quadruped control."""

    def __init__(self, obs_dim: int, act_dim: int, hidden1: int = 512, hidden2: int = 256) -> None:
        super().__init__()
        self.actor_net = nn.Sequential(
            _ortho_init(nn.Linear(obs_dim, hidden1)),
            nn.LayerNorm(hidden1),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden1, hidden2)),
            nn.LayerNorm(hidden2),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden2, act_dim), gain=0.01),
        )
        self.log_std = nn.Parameter(torch.full((act_dim,), -0.85))

        self.critic_net = nn.Sequential(
            _ortho_init(nn.Linear(obs_dim, hidden1)),
            nn.LayerNorm(hidden1),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden1, hidden2)),
            nn.LayerNorm(hidden2),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden2, 1), gain=1.0),
        )

    def get_value(self, obs: torch.Tensor) -> torch.Tensor:
        return self.critic_net(obs).squeeze(-1)

    def get_action_and_value(
        self,
        obs: torch.Tensor,
        action: torch.Tensor | None = None,
        deterministic: bool = False,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        mean = torch.tanh(self.actor_net(obs))
        log_std = torch.clamp(self.log_std, -2.5, -0.15)
        std = torch.exp(log_std).expand_as(mean)
        dist = Normal(mean, std)

        if action is None:
            action = mean if deterministic else dist.sample()

        log_prob = dist.log_prob(action).sum(-1)
        entropy = dist.entropy().sum(-1)
        value = self.critic_net(obs).squeeze(-1)
        return action, log_prob, entropy, value

    @torch.no_grad()
    def act_deterministic(self, obs: torch.Tensor) -> torch.Tensor:
        return torch.tanh(self.actor_net(obs))


class AMPDiscriminator(nn.Module):
    """LSGAN Style Discriminator scoring (s_t^amp, s_{t+1}^amp) creature motion transitions."""

    def __init__(self, amp_trans_dim: int, hidden: int = 256) -> None:
        super().__init__()
        self.net = nn.Sequential(
            _ortho_init(nn.Linear(amp_trans_dim, hidden)),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden, hidden // 2)),
            nn.SiLU(),
            _ortho_init(nn.Linear(hidden // 2, 1), gain=1.0),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)

    @torch.no_grad()
    def style_reward(self, x: torch.Tensor) -> torch.Tensor:
        """AMP LSGAN reward in [0, 1]: max(0, 1 - 0.25 * (D(x) - 1)^2)."""
        logits = self.forward(x)
        r = 1.0 - 0.25 * torch.square(logits - 1.0)
        return torch.clamp(r, 0.0, 1.0)
