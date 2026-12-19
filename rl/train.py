#!/usr/bin/env python3
"""Train PPO on parallel Rogue Legacy game instances (Phase 8)."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from reward_gui import REWARD_KEYS, RewardImGui, format_events
from rogue_env import REPO_ROOT, RogueLegacyEnv
from reward_wrapper import REWARD_MODES, RewardModeWrapper


class TimestepCheckpointCallback(BaseCallback):
    """Save periodic checkpoints and keep a best-reward model (rolling ep_rew_mean)."""

    def __init__(
        self,
        save_freq: int,
        save_path: str | Path,
        name_prefix: str = "ppo_rl",
        verbose: int = 1,
        imgui: bool = False,
        n_envs: int = 1,
        tracked_rank: int = 0,
        watch: bool = False,
    ) -> None:
        super().__init__(verbose)
        self.save_freq = int(save_freq)
        if self.save_freq <= 0:
            raise ValueError("checkpoint frequency must be > 0")
        self.save_path = Path(save_path)
        self.name_prefix = name_prefix
        self._best_zip_path = self.save_path / f"{self.name_prefix}_best.zip"
        self._best_metadata_path = self.save_path / f"{self.name_prefix}_best.json"
        self._next_save: int | None = None
        self.best_mean_reward: float | None = None
        self.best_timesteps: int = 0
        self.best_model_path: Path | None = None
        self._imgui_enabled = bool(imgui)
        self._n_envs = max(1, int(n_envs))
        self._tracked_rank = min(max(0, int(tracked_rank)), self._n_envs - 1)
        self._watch = bool(watch)
        self._reward_gui: RewardImGui | None = None
        self._env_returns: list[float] = []
        self._env_last_rewards: list[float] = []
        self._env_steps: list[int] = []
        self._env_cumulative: list[dict[str, float]] = []
        self._tracked_events: deque[str] = deque(maxlen=6)
        self._last_tracked_breakdown: dict[str, float] | None = None
        self._last_tracked_action: int | str = "-"
        self._last_tracked_seed: int | str = "-"
        self._last_gui_render = 0.0
        self._pending_gui_resets: set[int] = set()

    def _load_best_state(self) -> None:
        """Restore the all-time best score across training runs/resumes."""
        if self._best_metadata_path.is_file() and self._best_zip_path.is_file():
            try:
                data = json.loads(self._best_metadata_path.read_text(encoding="utf-8"))
                mean_reward = float(data["mean_ep_reward"])
                timesteps = int(data["timesteps"])
                self.best_mean_reward = mean_reward
                self.best_timesteps = timesteps
                self.best_model_path = self._best_zip_path.resolve()
                if self.verbose >= 1:
                    print(
                        f"[train] loaded all-time best model: {self.best_model_path} "
                        f"(mean_ep_reward={mean_reward:.3f}, timesteps={timesteps})"
                    )
                return
            except Exception as exc:
                print(f"[train] warning: could not read best metadata {self._best_metadata_path}: {exc}",
                      file=sys.stderr)

        # Backward compatibility: recover the all-time best score from saved
        # checkpoints (including earlier best/final files that may have been
        # overwritten by an older run without persistent best tracking).
        candidates: dict[Path, Path] = {}
        for pattern in (
            f"{self.name_prefix}_best.zip",
            f"{self.name_prefix}_*_steps.zip",
            f"{self.name_prefix}_final.zip",
        ):
            for path in self.save_path.glob(pattern):
                if path.is_file():
                    candidates[path.resolve()] = path
        best_found: tuple[float, int, Path] | None = None
        for path in sorted(candidates.values(), key=lambda p: (p.stat().st_mtime, p.name)):
            try:
                previous = PPO.load(str(path), device="cpu")
                buffer = getattr(previous, "ep_info_buffer", None) or []
                if not buffer:
                    continue
                mean_reward = float(sum(float(ep["r"]) for ep in buffer) / len(buffer))
                timesteps = int(previous.num_timesteps)
                if best_found is None or mean_reward > best_found[0] + 1e-9:
                    best_found = (mean_reward, timesteps, path)
            except Exception:
                continue
        if best_found is None:
            if candidates:
                print(
                    f"[train] warning: existing best model {self._best_zip_path} "
                    "has no saved episode stats; it will be overwritten by the next improvement",
                    file=sys.stderr,
                )
            return

        mean_reward, timesteps, source_path = best_found
        self.best_mean_reward = mean_reward
        self.best_timesteps = timesteps
        self.best_model_path = self._best_zip_path.resolve()
        if source_path != self.best_model_path:
            temp_zip = self._best_zip_path.with_name(self._best_zip_path.name + ".tmp")
            shutil.copy2(source_path, temp_zip)
            temp_zip.replace(self._best_zip_path)
        self._write_best_metadata()
        if self.verbose >= 1:
            print(
                f"[train] recovered all-time best model: {self.best_model_path} "
                f"(mean_ep_reward={mean_reward:.3f}, timesteps={timesteps}, "
                f"from={source_path.name})"
            )

    def _write_best_metadata(self) -> None:
        if self.best_mean_reward is None:
            return
        metadata = {
            "mean_ep_reward": float(self.best_mean_reward),
            "timesteps": int(self.best_timesteps),
            "model": self._best_zip_path.name,
            "run_name": self.name_prefix,
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        temp_path = self._best_metadata_path.with_name(self._best_metadata_path.name + ".tmp")
        temp_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        temp_path.replace(self._best_metadata_path)

    def _on_training_start(self) -> None:
        current = int(self.num_timesteps)
        self._next_save = ((current // self.save_freq) + 1) * self.save_freq
        self.save_path.mkdir(parents=True, exist_ok=True)
        self._load_best_state()
        self._env_returns = [0.0] * self._n_envs
        self._env_last_rewards = [0.0] * self._n_envs
        self._env_steps = [0] * self._n_envs
        self._env_cumulative = [{key: 0.0 for key in REWARD_KEYS} for _ in range(self._n_envs)]
        self._tracked_events = deque(maxlen=6)
        self._last_tracked_breakdown = None
        self._pending_gui_resets = set()
        self._reward_gui = RewardImGui(
            title="Rogue Legacy Training Rewards",
            enabled=self._imgui_enabled,
            n_envs=self._n_envs,
        )
        if self._reward_gui.enabled:
            self._render_training_gui(force=True)

    def close_reward_gui(self) -> None:
        if self._reward_gui is not None:
            self._reward_gui.close()
            self._reward_gui = None

    def _render_training_gui(self, force: bool = False) -> None:
        if self._reward_gui is None or not self._reward_gui.enabled:
            return
        now = time.monotonic()
        if not force and now - self._last_gui_render < 0.05:
            return
        self._last_gui_render = now
        r = self._tracked_rank
        env_rows = []
        for i in range(self._n_envs):
            env_rows.append(
                f"env {i}: return {self._env_returns[i]:+8.3f}  "
                f"last {self._env_last_rewards[i]:+7.3f}  step {self._env_steps[i]}"
            )
        try:
            step = int(self.locals.get("infos", [{}])[r].get("episode_step", self._env_steps[r]))
        except Exception:
            step = self._env_steps[r]
        header = (
            f"TRAINING — {int(self.num_timesteps)} steps — "
            f"{'watching' if self._watch else 'tracking'} env {r}"
        )
        status = "watch window active" if self._watch else "no render window"
        self._reward_gui.update(
            header=header,
            episode_return=self._env_returns[r],
            last_reward=self._env_last_rewards[r],
            step=step,
            action=self._last_tracked_action,
            seed=self._last_tracked_seed,
            cumulative=self._env_cumulative[r],
            last_breakdown=self._last_tracked_breakdown,
            env_rows=env_rows,
            events=list(self._tracked_events),
            status=status,
        )
        self._reward_gui.render()

    def _update_best_model(self) -> None:
        buffer = getattr(self.model, "ep_info_buffer", None)
        if not buffer:
            return
        mean_reward = float(sum(float(ep["r"]) for ep in buffer) / len(buffer))
        if self.best_mean_reward is not None and mean_reward <= self.best_mean_reward + 1e-9:
            return
        self.best_mean_reward = mean_reward
        self.best_timesteps = int(self.num_timesteps)
        path = self.save_path / f"{self.name_prefix}_best"
        self.model.save(str(path))
        self.best_model_path = Path(str(path) + ".zip").resolve()
        self._write_best_metadata()
        if self.verbose >= 1:
            print(
                f"[train] new all-time best model saved: {self.best_model_path} "
                f"(mean_ep_reward={mean_reward:.3f}, timesteps={self.best_timesteps})"
            )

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

        if self._reward_gui is not None and self._reward_gui.enabled:
            self._update_training_gui_state()
            self._render_training_gui()
        return True

    def _update_training_gui_state(self) -> None:
        infos = self.locals.get("infos") or []
        rewards = self.locals.get("rewards")
        dones = self.locals.get("dones")
        if rewards is None or not infos:
            return
        n = min(len(infos), self._n_envs, len(rewards))
        for idx in self._pending_gui_resets:
            if idx < self._n_envs:
                self._env_returns[idx] = 0.0
                self._env_last_rewards[idx] = 0.0
                self._env_steps[idx] = 0
                self._env_cumulative[idx] = {key: 0.0 for key in REWARD_KEYS}
        self._pending_gui_resets.clear()
        for i in range(n):
            reward = float(rewards[i])
            info = infos[i] if isinstance(infos[i], dict) else {}
            breakdown = info.get("reward_breakdown")
            if isinstance(breakdown, dict):
                for key in REWARD_KEYS:
                    self._env_cumulative[i][key] += float(breakdown.get(key, 0.0))
            self._env_returns[i] += reward
            self._env_last_rewards[i] = reward
            step_val = info.get("episode_step")
            if isinstance(step_val, int):
                self._env_steps[i] = step_val
            else:
                self._env_steps[i] += 1

            if i == self._tracked_rank:
                self._last_tracked_breakdown = dict(breakdown) if isinstance(breakdown, dict) else None
                self._last_tracked_action = info.get("action", "-")
                self._last_tracked_seed = info.get("game_seed", "-")
                if isinstance(breakdown, dict):
                    event_text = format_events(breakdown)
                    if event_text:
                        self._tracked_events.append(
                            f"step {step_val}: {event_text}  => {reward:+.3f}"
                        )

            if dones is not None and bool(dones[i]):
                self._pending_gui_resets.add(i)

    def _on_rollout_end(self) -> None:
        self._update_best_model()

    def _on_training_end(self) -> None:
        self._update_best_model()
        self.close_reward_gui()


def parse_net_arch(value: str) -> list[int]:
    parts = [part.strip() for part in value.replace("x", ",").split(",") if part.strip()]
    if not parts:
        raise ValueError("net arch must list at least one hidden layer size, e.g. 512,512")
    layers: list[int] = []
    for part in parts:
        try:
            size = int(part)
        except ValueError as exc:
            raise ValueError(f"invalid net arch layer {part!r}; expected positive integers") from exc
        if size <= 0:
            raise ValueError("net arch layer sizes must be > 0")
        layers.append(size)
    return layers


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


def make_env(rank: int, base_seed: int, frame_skip: int, game_log_dir: str | None,
             reward_mode: str = "full", watch: bool = True, watch_rank: int = 0,
             watch_all: bool = False, watch_realtime: bool = False, fixed_seed: bool = True,
             guide_right_rooms: int = 2, window_width: int | None = None,
             window_height: int | None = None, window_x: int | None = None,
             window_y: int | None = None, enemies: str = "normal"):
    def _init():
        log_path = None
        if game_log_dir:
            log_path = Path(game_log_dir) / f"game_{rank}.log"
        rendered = bool(watch and (watch_all or rank == watch_rank))
        env = RogueLegacyEnv(
            seed=base_seed if fixed_seed else base_seed + rank,
            fixed_seed=fixed_seed,
            guide_right_rooms=guide_right_rooms,
            frame_skip=frame_skip,
            log_path=log_path,
            no_render=not rendered,
            real_time=watch_realtime if rendered else False,
            window_width=window_width if rendered else None,
            window_height=window_height if rendered else None,
            window_x=window_x if rendered else None,
            window_y=window_y if rendered else None,
            enemies=enemies,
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
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--vary-seeds", action="store_true",
                        help="offset seeds per env and sample new seeds per episode "
                             "(default: every env and episode uses --seed)")
    parser.add_argument("--frame-skip", type=int, default=4)
    parser.add_argument("--enemies", choices=["normal", "static", "none"], default="normal",
                        help="enemy handling: normal (vanilla AI), static (frozen at spawn, no AI), "
                             "none (all enemies removed) (default: normal)")
    parser.add_argument("--reward-mode", choices=REWARD_MODES, default="full",
                        help="'combat' masks only the room-entry reward component")
    parser.add_argument("--guide-right-rooms", type=int, default=2,
                        help="auto-walk straight right through N intro rooms at each reset "
                             "(default: 2; use 0 to start in the hub)")
    parser.add_argument("--n-steps", type=int, default=2048)
    parser.add_argument("--batch-size", type=int, default=512)
    parser.add_argument("--n-epochs", type=int, default=10)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--ent-coef", type=float, default=0.01,
                        help="PPO entropy bonus coefficient (default 0.01 to discourage action collapse)")
    parser.add_argument("--net-arch", default="512,512",
                        help="comma-separated hidden layer sizes shared by pi and vf MLP heads "
                             "(default: 512,512 for the 3236-dim observation)")
    parser.add_argument("--target-kl", type=float, default=0.03,
                        help="optional KL early-stop threshold for PPO epochs; <= 0 disables (default: 0.03)")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--watch-after", action="store_true",
                        help="after training, watch the final model play in real time")
    parser.add_argument("--watch-after-best", action="store_true",
                        help="after training, watch the best-reward model (highest rolling mean episode reward) instead of final; implies --watch-after")
    parser.add_argument("--watch-after-episodes", type=int, default=1,
                        help="number of rendered real-time episodes to watch after training")
    parser.add_argument("--watch-after-max-steps", type=int, default=0,
                        help="optional per-episode step cap for --watch-after/--watch-after-best")
    parser.add_argument("--game-log-dir", default=None,
                        help="optional directory for per-env game stdout/stderr logs")
    parser.add_argument("--watch", dest="watch", action="store_true",
                        help="render one env in a visible game window while training (default: on)")
    parser.add_argument("--no-watch", dest="watch", action="store_false",
                        help="run all training envs with no rendering (fastest)")
    parser.add_argument("--watch-rank", type=int, default=0,
                        help="which env rank to render when --watch is on (default: 0)")
    parser.add_argument("--watch-all", action="store_true",
                        help="render every training env window at once instead of only --watch-rank")
    parser.add_argument("--watch-size", default="880x480",
                        help="size of rendered game window(s) as WIDTHxHEIGHT (default: 880x480)")
    parser.add_argument("--watch-realtime", action="store_true",
                        help="pace the watched env to real time (much slower training)")
    parser.add_argument("--imgui", dest="imgui", action="store_true",
                        help="show live Dear ImGui reward window (disabled by default)")
    parser.add_argument("--no-imgui", dest="imgui", action="store_false",
                        help="disable the Dear ImGui reward window")
    parser.set_defaults(watch=True, imgui=False)
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.n_envs < 1:
        raise SystemExit("--n-envs must be >= 1")
    if args.total_timesteps < 0:
        raise SystemExit("--total-timesteps must be >= 0")
    if args.guide_right_rooms < 0:
        raise SystemExit("--guide-right-rooms must be >= 0")
    if (args.watch_after or args.watch_after_best) and args.watch_after_episodes < 1:
        raise SystemExit("--watch-after-episodes must be >= 1")
    if args.watch_after_max_steps < 0:
        raise SystemExit("--watch-after-max-steps must be >= 0")
    if args.checkpoint_freq <= 0:
        raise SystemExit("--checkpoint-freq must be > 0")
    if args.ent_coef < 0:
        raise SystemExit("--ent-coef must be >= 0")
    try:
        net_arch = parse_net_arch(args.net_arch)
    except ValueError as exc:
        raise SystemExit(str(exc))
    if args.watch and not (0 <= args.watch_rank < args.n_envs):
        raise SystemExit("--watch-rank must be in [0, --n-envs)")
    if args.watch_all and not args.watch:
        raise SystemExit("--watch-all cannot be combined with --no-watch")
    try:
        watch_width, watch_height = parse_window_size(args.watch_size)
    except ValueError as exc:
        raise SystemExit(str(exc))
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
        f"ent_coef={args.ent_coef} "
        f"net_arch={','.join(str(v) for v in net_arch)} "
        f"target_kl={args.target_kl} "
        f"seed_mode={'varied' if args.vary_seeds else 'fixed'} "
        f"guide_right_rooms={args.guide_right_rooms} "
        f"enemies={args.enemies} "
        f"watch={('all' if args.watch_all else args.watch_rank) if args.watch else 'off'}"
        + (f" ({watch_width}x{watch_height})" if args.watch else "")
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
        imgui=args.imgui,
        n_envs=args.n_envs,
        tracked_rank=args.watch_rank if args.watch else 0,
        watch=args.watch,
    )

    started = time.perf_counter()
    try:
        watch_cols = math.isqrt(args.n_envs - 1) + 1
        env_fns = []
        for rank in range(args.n_envs):
            rendered = bool(args.watch and (args.watch_all or rank == args.watch_rank))
            window_x = None
            window_y = None
            if rendered and args.watch_all:
                window_x = (rank % watch_cols) * watch_width
                window_y = (rank // watch_cols) * (watch_height + 32)
            env_fns.append(
                make_env(
                    rank, args.seed, args.frame_skip, args.game_log_dir,
                    args.reward_mode, args.watch, args.watch_rank, args.watch_all,
                    args.watch_realtime,
                    fixed_seed=not args.vary_seeds, guide_right_rooms=args.guide_right_rooms,
                    window_width=watch_width if rendered else None,
                    window_height=watch_height if rendered else None,
                    window_x=window_x, window_y=window_y,
                    enemies=args.enemies,
                )
            )
        vec_env = SubprocVecEnv(env_fns)
        vec_env = VecMonitor(vec_env)

        if resume_path is not None:
            model = PPO.load(
                str(resume_path),
                env=vec_env,
                device=args.device,
                tensorboard_log=str(log_dir),
            )
            model.ent_coef = float(args.ent_coef)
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
                ent_coef=args.ent_coef,
                target_kl=args.target_kl if args.target_kl > 0 else None,
                policy_kwargs={"net_arch": {"pi": net_arch, "vf": net_arch}},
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
        callback.close_reward_gui()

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

    if callback.best_model_path is not None:
        print(
            f"[train] all-time best model: {callback.best_model_path} "
            f"(mean_ep_reward={callback.best_mean_reward:.3f}, timesteps={callback.best_timesteps})"
        )

    elapsed = time.perf_counter() - started
    print(f"[train] done in {elapsed:.2f}s")

    want_watch = args.watch_after or args.watch_after_best
    watch_zip = saved_final_zip
    watch_label = "final"
    if args.watch_after_best:
        if callback.best_model_path is not None and callback.best_model_path.is_file():
            watch_zip = callback.best_model_path
            watch_label = "best-reward"
        else:
            print("[train] no best model checkpoint was saved; falling back to final model")

    if want_watch and exit_code == 0 and watch_zip is not None:
        import subprocess

        print(
            f"[train] watching {watch_label} model in real time "
            f"({args.watch_after_episodes} episode(s)): {watch_zip}"
        )
        watch_args = [
            "--model", str(watch_zip),
            "--episodes", str(args.watch_after_episodes),
            "--seed", str(args.seed),
            "--same-seed",
            "--frame-skip", str(args.frame_skip),
            "--guide-right-rooms", str(args.guide_right_rooms),
            "--reward-mode", args.reward_mode,
            "--enemies", args.enemies,
            "--window-size", f"{watch_width}x{watch_height}",
            "--device", args.device,
            "--imgui" if args.imgui else "--no-imgui",
        ]
        if args.watch_after_max_steps:
            watch_args.extend(["--max-steps", str(args.watch_after_max_steps)])
        evaluate_script = Path(__file__).resolve().with_name("evaluate.py")
        try:
            watch_code = subprocess.call([sys.executable, str(evaluate_script), *watch_args])
        except KeyboardInterrupt:
            print("[train] watch stopped by user")
            watch_code = 0
        if watch_code not in (0, -2, 130):
            exit_code = watch_code

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
