#!/usr/bin/env python3
"""Record episode trajectories/steps to JSONL for Phase 9 exploit analysis."""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from stable_baselines3 import PPO

from reward_wrapper import REWARD_MODES, RewardModeWrapper
from rogue_env import REPO_ROOT, RogueLegacyEnv


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=None,
                        help="PPO .zip model; omit to record random-policy episodes")
    parser.add_argument("--episodes", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--same-seed", action="store_true",
                        help="use --seed for every episode instead of seed+episode")
    parser.add_argument("--max-steps", type=int, default=0,
                        help="per-episode cap (0 = rely on env termination)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--guide-right-rooms", type=int, default=2,
                        help="auto-walk right through N intro rooms at each reset (default: 2)")
    parser.add_argument("--reward-mode", choices=REWARD_MODES, default="full")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--stochastic", action="store_true")
    parser.add_argument("--out", default=str(REPO_ROOT / "rl" / "runs" / "recorded_episodes.jsonl"))
    parser.add_argument("--game-log", default=None)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.episodes < 1:
        raise SystemExit("--episodes must be >= 1")
    if args.max_steps < 0:
        raise SystemExit("--max-steps must be >= 0")

    model = None
    if args.model is not None:
        model_path = Path(args.model).expanduser()
        if not model_path.exists() and model_path.suffix.lower() != ".zip":
            with_zip = model_path.with_name(model_path.name + ".zip")
            if with_zip.exists():
                model_path = with_zip
        if not model_path.is_file():
            raise FileNotFoundError(f"model not found: {model_path}")
        model = PPO.load(str(model_path), device=args.device)
        print(f"[record] loaded model: {model_path}")
    else:
        print("[record] no model given; using random actions")

    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    env = RogueLegacyEnv(
        seed=args.seed,
        frame_skip=args.frame_skip,
        guide_right_rooms=args.guide_right_rooms,
        log_path=args.game_log,
    )
    env = RewardModeWrapper(env, reward_mode=args.reward_mode)
    rng = random.Random(args.seed)

    try:
        with out_path.open("w", encoding="utf-8") as fh:
            for episode in range(args.episodes):
                episode_seed = args.seed if args.same_seed else args.seed + episode
                obs, info = env.reset(seed=episode_seed)
                episode_return = 0.0
                raw_total = 0.0
                component_sums: dict[str, float] = {}
                steps = 0
                terminated = False
                truncated = False

                while True:
                    if model is None:
                        action = rng.randrange(env.action_space.n)
                    else:
                        action_arr, _ = model.predict(obs, deterministic=not args.stochastic)
                        action = int(action_arr)

                    obs, reward, terminated, truncated, info = env.step(action)
                    reward = float(reward)
                    episode_return += reward
                    breakdown = info.get("reward_breakdown", {}) if isinstance(info, dict) else {}
                    if isinstance(breakdown, dict):
                        for key, value in breakdown.items():
                            component_sums[key] = component_sums.get(key, 0.0) + float(value)
                        raw_total += sum(float(v) for v in breakdown.values())
                    steps += 1

                    record = {
                        "episode": episode,
                        "step": steps - 1,
                        "seed": episode_seed,
                        "action": action,
                        "reward": reward,
                        "terminated": bool(terminated),
                        "truncated": bool(truncated),
                        "obs_player": [float(v) for v in obs[:12]],
                        "obs_enemies": [float(v) for v in obs[12:32]],
                        "obs_projectiles": [float(v) for v in obs[32:52]],
                        "obs_doors": [float(v) for v in obs[129:133]],
                        "info": info,
                    }
                    fh.write(json.dumps(record, separators=(",", ":")) + "\n")

                    if terminated or truncated:
                        break
                    if args.max_steps and steps >= args.max_steps:
                        break

                print(
                    f"episode {episode + 1}/{args.episodes}: seed={episode_seed} "
                    f"return={episode_return:.3f} raw_total={raw_total:.3f} "
                    f"steps={steps} terminated={terminated} truncated={truncated} "
                    f"components={{{', '.join(f'{k}:{v:.3f}' for k, v in sorted(component_sums.items()))}}}"
                )
    finally:
        env.close()

    print(f"[record] wrote episodes to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
