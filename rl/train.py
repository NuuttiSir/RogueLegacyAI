#!/usr/bin/env python3
"""Train PPO on parallel Rogue Legacy game instances (Phase 8)."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from rogue_env import REPO_ROOT, RogueLegacyEnv
from reward_wrapper import REWARD_MODES, RewardModeWrapper


class TimestepCheckpointCallback(BaseCallback):
    """Save a model checkpoint every ``save_freq`` total environment steps."""

    def __init__(
        self,
        save_freq: int,
        save_path: str | Path,
        name_prefix: str = "ppo_rl",
        verbose: int = 1,
    ) -> None:
        super().__init__(verbose)
        self.save_freq = int(save_freq)
        if self.save_freq <= 0:
            raise ValueError("checkpoint frequency must be > 0")
        self.save_path = Path(save_path)
        self.name_prefix = name_prefix
        self._next_save: int | None = None

    def _on_training_start(self) -> None:
        current = int(self.num_timesteps)
        self._next_save = ((current // self.save_freq) + 1) * self.save_freq
        self.save_path.mkdir(parents=True, exist_ok=True)

    def _on_step(self) -> bool:
        if self._next_save is None:
            current = int(self.num_timesteps)
            self._next_save = ((current // self.save_freq) + 1) * self.save_freq
        if int(self.num_timesteps) >= self._next_save:
            path = self.save_path / f"{self.name_prefix}_{int(self.num_timesteps)}_steps"
            self.model.save(str(path))
            if self.verbose >= 1:
                print(f"[train] checkpoint saved: {path}.zip (timesteps={int(self.num_timesteps)})")
            while self._next_save <= int(self.num_timesteps):
                self._next_save += self.save_freq
        return True


def make_env(rank: int, base_seed: int, frame_skip: int, game_log_dir: str | None,
             reward_mode: str = "full", watch: bool = True, watch_rank: int = 0,
             watch_realtime: bool = False, fixed_seed: bool = True,
             guide_right_rooms: int = 2):
    def _init():
        log_path = None
        if game_log_dir:
            log_path = Path(game_log_dir) / f"game_{rank}.log"
        rendered = bool(watch and rank == watch_rank)
        env = RogueLegacyEnv(
            seed=base_seed if fixed_seed else base_seed + rank,
            fixed_seed=fixed_seed,
            guide_right_rooms=guide_right_rooms,
            frame_skip=frame_skip,
            log_path=log_path,
            no_render=not rendered,
            real_time=watch_realtime if rendered else False,
        )
        return RewardModeWrapper(env, reward_mode=reward_mode)

    return _init


def resolve_checkpoint(value: str, checkpoint_dir: Path) -> Path:
    if value.strip().lower() == "latest":
        candidates = sorted(
            checkpoint_dir.glob("*.zip"),
            key=lambda path: (path.stat().st_mtime, path.name),
        )
        if not candidates:
            raise FileNotFoundError(f"no checkpoints found in {checkpoint_dir}")
        return candidates[-1]

    path = Path(value).expanduser()
    if not path.exists() and path.suffix.lower() != ".zip":
        with_zip = path.with_name(path.name + ".zip")
        if with_zip.exists():
            path = with_zip
    if not path.is_file():
        raise FileNotFoundError(f"checkpoint not found: {path}")
    return path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n-envs", type=int, default=4,
                        help="parallel game instances (SubprocVecEnv)")
    parser.add_argument("--total-timesteps", type=int, default=20_000,
                        help="training steps (additional steps when --resume is used)")
    parser.add_argument("--checkpoint-freq", type=int, default=10_000,
                        help="save a checkpoint every N total environment steps")
    parser.add_argument("--log-dir", default=str(REPO_ROOT / "rl" / "runs"),
                        help="TensorBoard log directory")
    parser.add_argument("--checkpoint-dir", default=str(REPO_ROOT / "rl" / "checkpoints"),
                        help="checkpoint output/--resume latest directory")
    parser.add_argument("--run-name", default="ppo_rl",
                        help="checkpoint filename prefix")
    parser.add_argument("--resume", default=None,
                        help="checkpoint .zip to resume from, or 'latest'")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--vary-seeds", action="store_true",
                        help="offset seeds per env and sample new seeds per episode "
                             "(default: every env and episode uses --seed)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--reward-mode", choices=REWARD_MODES, default="full",
                        help="'combat' masks only the room-entry reward component")
    parser.add_argument("--guide-right-rooms", type=int, default=2,
                        help="auto-walk straight right through N intro rooms at each reset "
                             "(default: 2; use 0 to start in the hub)")
    parser.add_argument("--n-steps", type=int, default=512)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--n-epochs", type=int, default=5)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--watch-after", action="store_true",
                        help="after training, watch the final model play in real time")
    parser.add_argument("--watch-after-episodes", type=int, default=1,
                        help="number of rendered real-time episodes to watch after training")
    parser.add_argument("--game-log-dir", default=None,
                        help="optional directory for per-env game stdout/stderr logs")
    parser.add_argument("--watch", dest="watch", action="store_true",
                        help="render one env in a visible game window while training (default: on)")
    parser.add_argument("--no-watch", dest="watch", action="store_false",
                        help="run all training envs with no rendering (fastest)")
    parser.add_argument("--watch-rank", type=int, default=0,
                        help="which env rank to render when --watch is on (default: 0)")
    parser.add_argument("--watch-realtime", action="store_true",
                        help="pace the watched env to real time (much slower training)")
    parser.set_defaults(watch=True)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.n_envs < 1:
        raise SystemExit("--n-envs must be >= 1")
    if args.total_timesteps < 0:
        raise SystemExit("--total-timesteps must be >= 0")
    if args.guide_right_rooms < 0:
        raise SystemExit("--guide-right-rooms must be >= 0")
    if args.watch_after and args.watch_after_episodes < 1:
        raise SystemExit("--watch-after-episodes must be >= 1")
    if args.checkpoint_freq <= 0:
        raise SystemExit("--checkpoint-freq must be > 0")
    if args.watch and not (0 <= args.watch_rank < args.n_envs):
        raise SystemExit("--watch-rank must be in [0, --n-envs)")
    if args.watch and not os.environ.get("DISPLAY"):
        print("[train] warning: DISPLAY is unset; watched env may be hidden under xvfb-run")

    log_dir = Path(args.log_dir).expanduser().resolve()
    checkpoint_dir = Path(args.checkpoint_dir).expanduser().resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)

    resume_path = None
    if args.resume:
        resume_path = resolve_checkpoint(args.resume, checkpoint_dir).resolve()

    print(
        f"[train] n_envs={args.n_envs} total_timesteps={args.total_timesteps} "
        f"checkpoint_freq={args.checkpoint_freq} frame_skip={args.frame_skip} "
        f"reward_mode={args.reward_mode} seed={args.seed} "
        f"seed_mode={'varied' if args.vary_seeds else 'fixed'} "
        f"guide_right_rooms={args.guide_right_rooms} "
        f"watch={args.watch_rank if args.watch else 'off'}"
        + (" (realtime)" if args.watch and args.watch_realtime else "")
    )
    print(f"[train] tensorboard log dir: {log_dir}")
    print(f"[train] checkpoint dir: {checkpoint_dir}")
    if resume_path is not None:
        print(f"[train] resuming from: {resume_path}")

    vec_env = None
    model = None
    exit_code = 0
    callback = TimestepCheckpointCallback(
        save_freq=args.checkpoint_freq,
        save_path=checkpoint_dir,
        name_prefix=args.run_name,
    )

    started = time.perf_counter()
    try:
        env_fns = [
            make_env(rank, args.seed, args.frame_skip, args.game_log_dir,
                     args.reward_mode, args.watch, args.watch_rank, args.watch_realtime,
                     fixed_seed=not args.vary_seeds, guide_right_rooms=args.guide_right_rooms)
            for rank in range(args.n_envs)
        ]
        vec_env = SubprocVecEnv(env_fns)
        vec_env = VecMonitor(vec_env)

        if resume_path is not None:
            model = PPO.load(
                str(resume_path),
                env=vec_env,
                device=args.device,
                tensorboard_log=str(log_dir),
            )
        else:
            model = PPO(
                "MlpPolicy",
                vec_env,
                verbose=1,
                tensorboard_log=str(log_dir),
                seed=args.seed,
                device=args.device,
                n_steps=args.n_steps,
                batch_size=args.batch_size,
                n_epochs=args.n_epochs,
                learning_rate=args.learning_rate,
            )

        model.learn(
            total_timesteps=args.total_timesteps,
            callback=callback,
            reset_num_timesteps=resume_path is None,
            tb_log_name=args.run_name,
        )
    except KeyboardInterrupt:
        print("[train] interrupted by user; saving final model...")
        exit_code = 130
    except Exception as exc:
        print(f"[train] training error: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        if vec_env is not None:
            try:
                vec_env.close()
            except Exception as exc:
                print(f"[train] warning: error while closing envs: {exc}", file=sys.stderr)

    # Save the latest trained model even if interrupted or a game worker failed.
    saved_final_zip = None
    if model is not None:
        try:
            final_path = checkpoint_dir / f"{args.run_name}_final"
            model.save(str(final_path))
            saved_final_zip = Path(str(final_path) + ".zip").resolve()
            print(f"[train] final model saved: {saved_final_zip}")
        except Exception as exc:
            print(f"[train] failed to save final model: {exc}", file=sys.stderr)
            return 1

    elapsed = time.perf_counter() - started
    print(f"[train] done in {elapsed:.2f}s")

    if args.watch_after and exit_code == 0 and saved_final_zip is not None:
        import evaluate

        print(
            f"[train] watching final model in real time "
            f"({args.watch_after_episodes} episode(s)): {saved_final_zip}"
        )
        watch_args = [
            "--model", str(saved_final_zip),
            "--episodes", str(args.watch_after_episodes),
            "--seed", str(args.seed),
            "--same-seed",
            "--frame-skip", str(args.frame_skip),
            "--guide-right-rooms", str(args.guide_right_rooms),
            "--reward-mode", args.reward_mode,
            "--device", args.device,
        ]
        try:
            watch_code = evaluate.main(watch_args)
        except KeyboardInterrupt:
            print("[train] watch stopped by user")
            watch_code = 0
        if watch_code != 0:
            exit_code = watch_code

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
