#!/usr/bin/env python3
"""Watch the newest saved checkpoint play Rogue Legacy in real time."""

from __future__ import annotations

import argparse
import sys

import evaluate
from rogue_env import REPO_ROOT
from reward_wrapper import REWARD_MODES


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-dir", default=str(REPO_ROOT / "rl" / "checkpoints"),
                        help="directory containing saved model .zip files")
    parser.add_argument("--episodes", type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=0,
                        help="per-episode step cap (0 = rely on env termination)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--speed", type=float, default=1.0,
                        help="rendered playback speed multiplier (1.0 = real-time, 2.0 = 2x)")
    parser.add_argument("--window-size", default="880x480",
                        help="rendered game window size as WIDTHxHEIGHT (default: 880x480)")
    parser.add_argument("--guide-right-rooms", type=int, default=2)
    parser.add_argument("--reward-mode", choices=REWARD_MODES, default="full")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--stochastic", action="store_true")
    parser.add_argument("--game-log", default=None)
    parser.add_argument("--imgui", dest="imgui", action="store_true",
                        help="show live Dear ImGui reward window (disabled by default)")
    parser.add_argument("--no-imgui", dest="imgui", action="store_false",
                        help="disable the Dear ImGui reward window")
    parser.set_defaults(imgui=False)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    eval_args = [
        "--model", "latest",
        "--checkpoint-dir", args.checkpoint_dir,
        "--episodes", str(args.episodes),
        "--seed", str(args.seed),
        "--same-seed",
        "--frame-skip", str(args.frame_skip),
        "--speed", str(args.speed),
        "--window-size", args.window_size,
        "--guide-right-rooms", str(args.guide_right_rooms),
        "--reward-mode", args.reward_mode,
        "--device", args.device,
    ]
    if args.max_steps:
        eval_args.extend(["--max-steps", str(args.max_steps)])
    if args.stochastic:
        eval_args.append("--stochastic")
    if args.game_log:
        eval_args.extend(["--game-log", args.game_log])
    eval_args.append("--imgui" if args.imgui else "--no-imgui")
    return evaluate.main(eval_args)


if __name__ == "__main__":
    sys.exit(main())
