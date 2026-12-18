#!/usr/bin/env python3
"""Reward-mode wrapper for the Phase 9 curriculum."""

from __future__ import annotations

import gymnasium as gym


REWARD_MODES = ("full", "combat")


class RewardModeWrapper(gym.Wrapper):
    """Select which Phase 7 reward components are exposed to the agent.

    ``full`` uses the bridge reward unchanged (including room-entry reward).
    ``combat`` masks only the room-entry component so early training focuses
    on survival and damage; all other weights stay at their RLRewardConfig values.
    """

    def __init__(self, env: gym.Env, reward_mode: str = "full") -> None:
        super().__init__(env)
        if reward_mode not in REWARD_MODES:
            raise ValueError(f"unknown reward_mode {reward_mode!r}; choose from {REWARD_MODES}")
        self.reward_mode = reward_mode

    def step(self, action):
        obs, reward, terminated, truncated, info = self.env.step(action)
        if self.reward_mode == "combat" and isinstance(info, dict):
            breakdown = info.get("reward_breakdown")
            if isinstance(breakdown, dict):
                reward = float(reward) - float(breakdown.get("room", 0.0))
                info = dict(info)
                info["reward_mode"] = self.reward_mode
        return obs, reward, terminated, truncated, info

    def reset(self, **kwargs):
        obs, info = self.env.reset(**kwargs)
        if isinstance(info, dict):
            info = dict(info)
            info["reward_mode"] = self.reward_mode
        return obs, info
