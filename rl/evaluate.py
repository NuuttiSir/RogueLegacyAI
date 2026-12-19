#!/usr/bin/env python3
"""Load a PPO checkpoint and play Rogue Legacy with rendering ON (Phase 8)."""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import deque
from pathlib import Path

from stable_baselines3 import PPO

from reward_gui import REWARD_KEYS, RewardImGui, format_events
from rogue_env import REPO_ROOT, RogueLegacyEnv
from reward_wrapper import REWARD_MODES, RewardModeWrapper


def resolve_model(value: str, checkpoint_dir: Path) -> Path:
    if value.strip().lower() == "latest":
        candidates = sorted(
            checkpoint_dir.glob("*.zip"),
            key=lambda path: (path.stat().st_mtime, path.name),
        )
        if not candidates:
            raise FileNotFoundError(f"no models found in {checkpoint_dir}")
        return candidates[-1]

    path = Path(value).expanduser()
    if not path.exists() and path.suffix.lower() != ".zip":
        with_zip = path.with_name(path.name + ".zip")
        if with_zip.exists():
            path = with_zip
    if not path.is_file():
        raise FileNotFoundError(f"model not found: {path}")
    return path


def parse_window_size(value: str) -> tuple[int, int]:
    text = value.strip().lower().replace("×", "x")
    parts = text.split("x")
    if len(parts) != 2:
        raise ValueError(f"invalid window size {value!r}; expected WIDTHxHEIGHT, e.g. 880x480")
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError(f"invalid window size {value!r}; expected integers WIDTHxHEIGHT") from exc
    if width <= 0 or height <= 0:
        raise ValueError("window size dimensions must be > 0")
    return width, height


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True,
                        help="path to a PPO .zip model, or 'latest'")
    parser.add_argument("--checkpoint-dir", default=str(REPO_ROOT / "rl" / "checkpoints"),
                        help="directory searched by --model latest")
    parser.add_argument("--episodes", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--same-seed", action="store_true",
                        help="use --seed for every episode instead of seed+episode")
    parser.add_argument("--max-steps", type=int, default=0,
                        help="per-episode step cap (0 = rely on env termination)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--speed", type=float, default=1.0,
                        help="rendered playback speed multiplier (1.0 = real-time, 2.0 = 2x)")
    parser.add_argument("--window-size", default="880x480",
                        help="rendered game window size as WIDTHxHEIGHT (default: 880x480)")
    parser.add_argument("--guide-right-rooms", type=int, default=2,
                        help="auto-walk right through N intro rooms at each reset (default: 2)")
    parser.add_argument("--reward-mode", choices=REWARD_MODES, default="full",
                        help="'combat' masks only the room-entry reward component")
    parser.add_argument("--enemies", choices=["normal", "static", "none"], default="normal",
                        help="enemy handling: normal (vanilla AI), static (frozen at spawn, no AI), "
                             "none (all enemies removed) (default: normal)")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--stochastic", action="store_true",
                        help="sample actions instead of deterministic argmax")
    parser.add_argument("--game-log", default=None,
                        help="optional file for game stdout/stderr during evaluation")
    parser.add_argument("--imgui", dest="imgui", action="store_true",
                        help="show live Dear ImGui reward window (disabled by default)")
    parser.add_argument("--no-imgui", dest="imgui", action="store_false",
                        help="disable the Dear ImGui reward window")
    parser.set_defaults(imgui=False)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.episodes < 1:
        raise SystemExit("--episodes must be >= 1")
    if args.max_steps < 0:
        raise SystemExit("--max-steps must be >= 0")
    if args.speed <= 0:
        raise SystemExit("--speed must be > 0")
    try:
        window_width, window_height = parse_window_size(args.window_size)
    except ValueError as exc:
        raise SystemExit(str(exc))

    model_path = resolve_model(args.model, Path(args.checkpoint_dir).expanduser().resolve())
    model = PPO.load(str(model_path), device=args.device)
    print(f"[evaluate] loaded model: {model_path}")

    if not os.environ.get("DISPLAY"):
        print("[evaluate] warning: DISPLAY is unset; rendering will run inside xvfb-run and not be visible")

    env = RogueLegacyEnv(
        render_mode="human",
        seed=args.seed,
        frame_skip=args.frame_skip,
        guide_right_rooms=args.guide_right_rooms,
        playback_speed=args.speed,
        window_width=window_width,
        window_height=window_height,
        enemies=args.enemies,
        log_path=args.game_log,
    )
    env = RewardModeWrapper(env, reward_mode=args.reward_mode)
    gui = RewardImGui(title="Rogue Legacy RL Rewards", enabled=args.imgui, n_envs=1)
    try:
        if model.observation_space.shape != env.observation_space.shape:
            raise RuntimeError(
                f"model observation space {model.observation_space.shape} != "
                f"env observation space {env.observation_space.shape}"
            )
        if int(model.action_space.n) != int(env.action_space.n):
            raise RuntimeError(
                f"model action space {model.action_space} != env action space {env.action_space}"
            )

        returns = []
        for episode in range(args.episodes):
            episode_seed = args.seed if args.same_seed else args.seed + episode
            obs, info = env.reset(seed=episode_seed)
            episode_return = 0.0
            cumulative = {key: 0.0 for key in REWARD_KEYS}
            recent_events: deque[str] = deque(maxlen=6)
            steps = 0
            terminated = False
            truncated = False
            started = time.perf_counter()

            gui.update(
                header=f"EVALUATION — episode {episode + 1}/{args.episodes} — {model_path.name}",
                episode_return=episode_return,
                last_reward=0.0,
                step=0,
                action="-",
                seed=episode_seed,
                cumulative=cumulative,
                last_breakdown=None,
                events=list(recent_events),
                status="reset",
            )
            gui.render()

            while True:
                action, _ = model.predict(obs, deterministic=not args.stochastic)
                action_int = int(action)
                obs, reward, terminated, truncated, info = env.step(action_int)
                reward = float(reward)
                episode_return += reward
                steps += 1
                breakdown = info.get("reward_breakdown") if isinstance(info, dict) else None
                if isinstance(breakdown, dict):
                    for key in REWARD_KEYS:
                        cumulative[key] += float(breakdown.get(key, 0.0))
                    event_text = format_events(breakdown)
                    if event_text:
                        recent_events.append(
                            f"step {info.get('episode_step', steps)}: {event_text}  => {reward:+.3f}"
                        )
                gui_step = int(info.get("episode_step", steps)) if isinstance(info, dict) else steps
                status = (
                    "terminated (death)"
                    if terminated
                    else ("truncated" if truncated else f"running | episode return {episode_return:+.3f}")
                )
                gui.update(
                    header=f"EVALUATION — episode {episode + 1}/{args.episodes} — {model_path.name}",
                    episode_return=episode_return,
                    last_reward=reward,
                    step=gui_step,
                    action=action_int,
                    seed=episode_seed,
                    cumulative=cumulative,
                    last_breakdown=breakdown,
                    events=list(recent_events),
                    status=status,
                )
                gui.render()
                if terminated or truncated:
                    break
                if args.max_steps and steps >= args.max_steps:
                    break

            elapsed = time.perf_counter() - started
            returns.append(episode_return)
            reason = "terminated" if terminated else ("truncated" if truncated else "step-cap")
            print(
                f"episode {episode + 1}/{args.episodes}: seed={episode_seed} "
                f"return={episode_return:.3f} steps={steps} reason={reason} "
                f"elapsed={elapsed:.2f}s"
            )
        mean_return = sum(returns) / len(returns) if returns else 0.0
        print(f"summary: episodes={len(returns)} mean_return={mean_return:.3f}")
    finally:
        gui.close()
        env.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
