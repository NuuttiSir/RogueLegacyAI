#!/usr/bin/env python3
"""Run random actions for a fixed number of episodes and report returns/speed."""

from __future__ import annotations

import argparse
import random
import sys
import time

from rogue_env import RogueLegacyEnv


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=5000,
                        help="per-episode step cap (0 = rely on env termination)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--guide-right-rooms", type=int, default=2,
                        help="auto-walk right through N intro rooms at each reset (default: 2)")
    parser.add_argument("--log-dir", default=None,
                        help="optional directory for per-episode game logs")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.episodes < 1:
        raise SystemExit("--episodes must be >= 1")
    if args.max_steps < 0:
        raise SystemExit("--max-steps must be >= 0")

    log_path = None
    if args.log_dir is not None:
        from pathlib import Path
        log_path = Path(args.log_dir) / "random_agent_game.log"

    env = RogueLegacyEnv(
        seed=args.seed,
        frame_skip=args.frame_skip,
        guide_right_rooms=args.guide_right_rooms,
        log_path=log_path,
    )

    rng = random.Random(args.seed)
    returns = []
    total_steps = 0
    total_time = 0.0

    try:
        for episode in range(args.episodes):
            episode_seed = args.seed + episode
            obs, info = env.reset(seed=episode_seed)
            episode_return = 0.0
            steps = 0
            terminated = False
            truncated = False

            started = time.perf_counter()
            while True:
                action = rng.randrange(env.action_space.n)
                obs, reward, terminated, truncated, info = env.step(action)
                episode_return += float(reward)
                steps += 1
                if terminated or truncated:
                    break
                if args.max_steps and steps >= args.max_steps:
                    break
            elapsed = time.perf_counter() - started

            returns.append(episode_return)
            total_steps += steps
            total_time += elapsed
            print(
                f"episode {episode + 1}/{args.episodes}: seed={episode_seed} "
                f"return={episode_return:.3f} steps={steps} "
                f"terminated={terminated} truncated={truncated} "
                f"speed={steps / elapsed if elapsed > 0 else 0.0:.1f} steps/s"
            )
    finally:
        env.close()

    mean_return = sum(returns) / len(returns) if returns else 0.0
    speed = total_steps / total_time if total_time > 0 else 0.0
    print(
        f"summary: episodes={len(returns)} total_steps={total_steps} "
        f"mean_return={mean_return:.3f} steps/s={speed:.1f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
