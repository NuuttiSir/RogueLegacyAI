#!/usr/bin/env python3
"""Train PPO on parallel Rogue Legacy game instances (Phase 8)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from rogue_env import REPO_ROOT, RogueLegacyEnv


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


def make_env(rank: int, base_seed: int, frame_skip: int, game_log_dir: str | None):
    def _init():
        log_path = None
        if game_log_dir:
            log_path = Path(game_log_dir) / f"game_{rank}.log"
        return RogueLegacyEnv(
            seed=base_seed + rank,
            frame_skip=frame_skip,
            log_path=log_path,
        )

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
    parser.add_argument("--total-timesteps", type=int, default=1_000_000,
                        help="training steps (additional steps when --resume is used)")
    parser.add_argument("--checkpoint-freq", type=int, default=100_000,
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
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--n-steps", type=int, default=2048)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--n-epochs", type=int, default=10)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--game-log-dir", default=None,
                        help="optional directory for per-env game stdout/stderr logs")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.n_envs < 1:
        raise SystemExit("--n-envs must be >= 1")
    if args.total_timesteps < 0:
        raise SystemExit("--total-timesteps must be >= 0")
    if args.checkpoint_freq <= 0:
        raise SystemExit("--checkpoint-freq must be > 0")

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
        f"seed={args.seed}"
    )
    print(f"[train] tensorboard log dir: {log_dir}")
    print(f"[train] checkpoint dir: {checkpoint_dir}")
    if resume_path is not None:
        print(f"[train] resuming from: {resume_path}")

    vec_env = None
    callback = TimestepCheckpointCallback(
        save_freq=args.checkpoint_freq,
        save_path=checkpoint_dir,
        name_prefix=args.run_name,
    )

    started = time.perf_counter()
    try:
        env_fns = [
            make_env(rank, args.seed, args.frame_skip, args.game_log_dir)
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
    finally:
        if vec_env is not None:
            vec_env.close()

    # Save the latest trained model even if interrupted.
    try:
        if "model" in locals():
            final_path = checkpoint_dir / f"{args.run_name}_final"
            model.save(str(final_path))
            print(f"[train] final model saved: {final_path}.zip")
    except Exception as exc:
        print(f"[train] failed to save final model: {exc}", file=sys.stderr)
        return 1

    elapsed = time.perf_counter() - started
    print(f"[train] done in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
