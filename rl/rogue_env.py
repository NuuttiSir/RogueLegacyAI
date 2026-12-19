#!/usr/bin/env python3
"""Gymnasium environment wrapping the Rogue Legacy 1 TCP bridge (Phase 8)."""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import gymnasium as gym
import numpy as np
from gymnasium import spaces


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GAME_EXE = (
    REPO_ROOT / "RogueCastle" / "bin" / "x64" / "Debug" / "net40" / "RogueLegacy.exe"
)


def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


class RogueLegacyEnv(gym.Env):
    """Rogue Legacy 1 as a Gymnasium environment.

    Each env owns one game subprocess and talks to its localhost TCP bridge.
    The observation length is discovered from the first ``RESET`` response and
    the observation space is built from that length.
    """

    metadata = {"render_modes": ["human"], "render_fps": 60}

    def __init__(
        self,
        render_mode: str | None = None,
        seed: int = 1,
        fixed_seed: bool = False,
        guide_right_rooms: int = 0,
        frame_skip: int = 4,
        exe_path: str | os.PathLike[str] | None = None,
        mono_executable: str | None = None,
        host: str = "127.0.0.1",
        port: int | None = None,
        launch_timeout: float = 30.0,
        io_timeout: float = 30.0,
        shutdown_timeout: float = 5.0,
        real_time: bool | None = None,
        playback_speed: float = 1.0,
        window_width: int | None = None,
        window_height: int | None = None,
        window_x: int | None = None,
        window_y: int | None = None,
        enemies: str = "normal",
        no_render: bool | None = None,
        use_xvfb: bool | None = None,
        log_path: str | os.PathLike[str] | None = None,
        extra_env: Mapping[str, str] | None = None,
        game_args: Sequence[str] | None = None,
    ) -> None:
        super().__init__()

        if render_mode not in (None, "human"):
            raise ValueError(f"unsupported render_mode {render_mode!r}; use None or 'human'")
        if frame_skip < 1:
            raise ValueError("frame_skip must be >= 1")
        if playback_speed <= 0:
            raise ValueError("playback_speed must be > 0")
        if window_width is not None and window_width <= 0:
            raise ValueError("window_width must be > 0")
        if window_height is not None and window_height <= 0:
            raise ValueError("window_height must be > 0")
        if enemies not in ("normal", "static", "none"):
            raise ValueError(f"enemies must be 'normal', 'static' or 'none', got {enemies!r}")
        if guide_right_rooms < 0:
            raise ValueError("guide_right_rooms must be >= 0")
        if launch_timeout <= 0 or io_timeout <= 0 or shutdown_timeout <= 0:
            raise ValueError("timeouts must be positive")

        self.render_mode = render_mode
        if no_render is None:
            no_render = render_mode != "human"
        if render_mode == "human" and no_render:
            raise ValueError("render_mode='human' requires no_render=False")
        if real_time is None:
            real_time = render_mode == "human" and not no_render

        self._host = host
        self._port = int(port) if port is not None else find_free_port(host)
        self._frame_skip = int(frame_skip)
        self._launch_timeout = float(launch_timeout)
        self._io_timeout = float(io_timeout)
        self._shutdown_timeout = float(shutdown_timeout)
        self._no_render = bool(no_render)
        self._real_time = bool(real_time)
        self._playback_speed = float(playback_speed)
        self._window_width = int(window_width) if window_width is not None else None
        self._window_height = int(window_height) if window_height is not None else None
        self._window_x = int(window_x) if window_x is not None else None
        self._window_y = int(window_y) if window_y is not None else None
        self._enemies = str(enemies)
        self._initial_seed = int(seed)
        self._fixed_seed = bool(fixed_seed)
        self._guide_right_rooms = int(guide_right_rooms)
        self._extra_env = {str(k): str(v) for k, v in (extra_env or {}).items()}
        self._game_args = [str(arg) for arg in (game_args or [])]
        self._log_path = Path(log_path).expanduser() if log_path is not None else None
        self._log_handle = None

        if exe_path is None:
            exe_path = os.environ.get("RL_GAME_EXE", DEFAULT_GAME_EXE)
        self._exe_path = Path(exe_path).expanduser().resolve()
        if not self._exe_path.is_file():
            raise FileNotFoundError(
                f"game executable not found: {self._exe_path}\n"
                "Build it with: dotnet build -c Debug RogueLegacy.sln"
            )

        self._mono = mono_executable or os.environ.get("MONO", "mono")
        if self._exe_path.suffix.lower() == ".exe" and shutil.which(self._mono) is None:
            raise FileNotFoundError(f"mono executable not found: {self._mono}")

        xvfb_run = shutil.which("xvfb-run")
        if use_xvfb is None:
            use_xvfb = os.name == "posix" and not os.environ.get("DISPLAY") and xvfb_run is not None
        if use_xvfb and xvfb_run is None:
            raise FileNotFoundError("use_xvfb requested but xvfb-run is not installed")
        self._xvfb_run = xvfb_run if use_xvfb else None

        self.action_space = spaces.Discrete(13)
        self.observation_space: spaces.Box | None = None
        self._obs_len: int | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._sock: socket.socket | None = None
        self._reader = None
        self._closed = False
        self._pending_reset: tuple[int, dict[str, Any]] | None = None
        self._last_seed: int | None = None

        # Seed Gymnasium's RNG up front so seed=None resets are reproducible.
        super().reset(seed=self._initial_seed)

        try:
            self._launch()
            self._connect()
            reset_msg = self._reset_bridge(self._initial_seed)
            self._set_observation_space(reset_msg)
            self._pending_reset = (self._initial_seed, reset_msg)
        except Exception:
            self.close()
            raise

    @property
    def port(self) -> int:
        return self._port

    @property
    def game_command(self) -> list[str]:
        cmd: list[str] = []
        if self._xvfb_run is not None:
            cmd.extend([self._xvfb_run, "-a"])
        cmd.extend([
            self._mono,
            str(self._exe_path),
            "--seed",
            str(self._initial_seed),
            "--start-castle",
        ])
        cmd.extend(self._game_args)
        return cmd

    def _launch(self) -> None:
        env = os.environ.copy()
        env.update(self._extra_env)
        env["RL_AI"] = "1"
        env["RL_PORT"] = str(self._port)
        env["RL_FRAME_SKIP"] = str(self._frame_skip)
        env["RL_NO_RENDER"] = "1" if self._no_render else "0"
        env["RL_REAL_TIME"] = "1" if self._real_time else "0"
        env["RL_REAL_TIME_SPEED"] = f"{self._playback_speed:.6g}"
        env["RL_ENEMIES"] = self._enemies
        if self._window_width is not None:
            env["RL_WINDOW_WIDTH"] = str(self._window_width)
        if self._window_height is not None:
            env["RL_WINDOW_HEIGHT"] = str(self._window_height)
        if self._window_x is not None:
            env["RL_WINDOW_X"] = str(self._window_x)
        if self._window_y is not None:
            env["RL_WINDOW_Y"] = str(self._window_y)

        stdout: Any = subprocess.DEVNULL
        stderr: Any = subprocess.DEVNULL
        if self._log_path is not None:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = open(self._log_path, "wb")
            stdout = self._log_handle
            stderr = subprocess.STDOUT

        kwargs: dict[str, Any] = {
            "cwd": str(REPO_ROOT),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": stdout,
            "stderr": stderr,
        }
        if os.name == "posix":
            kwargs["start_new_session"] = True

        try:
            self._proc = subprocess.Popen(self.game_command, **kwargs)
        except Exception:
            if self._log_handle is not None:
                self._log_handle.close()
                self._log_handle = None
            raise

    def _connect(self) -> None:
        deadline = time.monotonic() + self._launch_timeout
        last_error: OSError | None = None
        while True:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"Rogue Legacy exited before the bridge connected "
                    f"(returncode={self._proc.returncode})"
                    + self._log_hint()
                )
            try:
                sock = socket.create_connection((self._host, self._port), timeout=5.0)
                break
            except OSError as exc:
                last_error = exc
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"could not connect to bridge at {self._host}:{self._port} "
                        f"within {self._launch_timeout:.1f}s: {last_error}"
                        + self._log_hint()
                    ) from last_error
                time.sleep(0.05)

        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(self._io_timeout)
            self._sock = sock
            self._reader = sock.makefile("rb")
        except Exception:
            try:
                sock.close()
            except OSError:
                pass
            raise

    def _log_hint(self) -> str:
        return f" (see {self._log_path})" if self._log_path is not None else ""

    def _request(self, line: str) -> dict[str, Any]:
        if self._closed or self._sock is None or self._reader is None:
            raise RuntimeError("environment is closed")
        try:
            self._sock.sendall((line + "\n").encode("utf-8"))
            raw = self._reader.readline()
        except OSError as exc:
            raise RuntimeError(f"bridge I/O failed for {line!r}: {exc}{self._log_hint()}") from exc
        if not raw:
            exit_code = self._proc.poll() if self._proc is not None else None
            raise RuntimeError(
                f"bridge closed connection while waiting for {line!r}"
                + (f" (game exit={exit_code})" if exit_code is not None else "")
                + self._log_hint()
            )
        try:
            message = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"invalid bridge JSON for {line!r}: {raw!r}{self._log_hint()}") from exc
        if not isinstance(message, dict) or "obs" not in message:
            raise RuntimeError(f"bridge response missing obs for {line!r}: {message}{self._log_hint()}")
        return message

    def _set_observation_space(self, msg: dict[str, Any]) -> None:
        obs = msg.get("obs")
        if not isinstance(obs, list) or not obs:
            raise RuntimeError(f"RESET returned invalid observation: {msg.get('obs')!r}")
        obs_len = len(obs)
        if self._obs_len is None:
            self._obs_len = obs_len
            self.observation_space = spaces.Box(
                low=-1.0, high=1.0, shape=(obs_len,), dtype=np.float32
            )
        elif obs_len != self._obs_len:
            raise RuntimeError(
                f"observation length changed: {obs_len} != {self._obs_len}"
            )

    def _reset_bridge(self, seed: int) -> dict[str, Any]:
        msg = self._request(f"RESET {seed}")
        self._set_observation_space(msg)
        return msg

    def _make_obs(self, msg: dict[str, Any]) -> np.ndarray:
        if self._obs_len is None or self.observation_space is None:
            raise RuntimeError("environment has not been reset yet")
        obs = np.asarray(msg["obs"], dtype=np.float32)
        if obs.shape != (self._obs_len,):
            raise RuntimeError(
                f"observation shape changed: {obs.shape} != ({self._obs_len},)"
            )
        if not np.all(np.isfinite(obs)):
            raise RuntimeError("bridge returned non-finite observation values")
        return obs

    def _info(self, msg: dict[str, Any]) -> dict[str, Any]:
        info = dict(msg.get("info") or {})
        if self._last_seed is not None:
            info["game_seed"] = self._last_seed
        return info

    def _guide_right_if_needed(self, obs: np.ndarray, info: dict[str, Any]):
        """Curriculum helper: walk right through the first intro rooms automatically."""
        target = self._guide_right_rooms
        if target <= 0:
            return obs, info

        guided = 0
        # Wait for the starting-room intro to finish and controls to unlock.
        while info.get("locked") is True and guided < 90:
            msg = self._request("STEP 0")
            obs = self._make_obs(msg)
            info = self._info(msg)
            guided += 1

        transitions = 0
        prev_x = float(obs[0])
        step_index = 0
        max_guide_steps = 1000
        while transitions < target and guided < max_guide_steps:
            action = 6 if (step_index % 2 == 0) else 2
            msg = self._request(f"STEP {action}")
            new_obs = self._make_obs(msg)
            new_info = self._info(msg)
            breakdown = new_info.get("reward_breakdown")
            room_event = isinstance(breakdown, dict) and float(breakdown.get("room", 0.0)) != 0.0
            x_wrap = prev_x > 0.5 and float(new_obs[0]) < -0.5
            if room_event or x_wrap:
                transitions += 1
            prev_x = float(new_obs[0])
            obs = new_obs
            info = new_info
            guided += 1
            step_index += 1
            if msg.get("done") or msg.get("truncated"):
                raise RuntimeError(
                    f"guided start terminated before reaching {target} rooms "
                    f"(steps={guided}, transitions={transitions})"
                )

        if transitions < target:
            raise RuntimeError(
                f"guided start reached only {transitions}/{target} rooms "
                f"within {guided} steps"
            )
        info = dict(info)
        info["guide_steps"] = guided
        info["guide_rooms"] = transitions
        return obs, info

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ):
        del options
        if self._closed:
            raise RuntimeError("environment is closed")
        try:
            pending = self._pending_reset
            self._pending_reset = None

            if self._fixed_seed:
                game_seed = self._initial_seed
            elif seed is not None:
                game_seed = int(seed)
            elif pending is not None:
                game_seed = pending[0]
            else:
                game_seed = int(self.np_random.integers(0, 2**31 - 1))

            super().reset(seed=seed)

            if pending is not None and pending[0] == game_seed:
                msg = pending[1]
            else:
                msg = self._reset_bridge(game_seed)

            self._last_seed = game_seed
            obs = self._make_obs(msg)
            info = self._info(msg)
            return self._guide_right_if_needed(obs, info)
        except Exception:
            self.close()
            raise

    def step(self, action):
        if self._closed:
            raise RuntimeError("environment is closed")
        if self.observation_space is None:
            raise RuntimeError("reset() must be called before step()")
        if not self.action_space.contains(action):
            raise ValueError(f"invalid action {action!r}; expected 0..12")
        action_int = int(action)
        try:
            msg = self._request(f"STEP {action_int}")
            obs = self._make_obs(msg)
            reward = float(msg["reward"])
            terminated = bool(msg["done"])
            truncated = bool(msg["truncated"])
            info = self._info(msg)
            return obs, reward, terminated, truncated, info
        except Exception:
            self.close()
            raise

    def render(self):
        if self.render_mode == "human":
            return None
        return None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True

        sock = self._sock
        reader = self._reader
        self._sock = None
        self._reader = None
        if sock is not None:
            try:
                sock.settimeout(min(1.0, self._shutdown_timeout))
                sock.sendall(b"CLOSE\n")
                if reader is not None:
                    try:
                        reader.readline()
                    except Exception:
                        pass
            except Exception:
                pass
            if reader is not None:
                try:
                    reader.close()
                except Exception:
                    pass
            try:
                sock.close()
            except Exception:
                pass

        proc = self._proc
        self._proc = None
        if proc is not None:
            self._stop_process(proc)

        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None

    def _stop_process(self, proc: subprocess.Popen[bytes]) -> None:
        try:
            proc.wait(timeout=min(2.0, self._shutdown_timeout))
            return
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass

        self._signal_process(proc, signal.SIGTERM)
        try:
            proc.wait(timeout=self._shutdown_timeout)
            return
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass

        self._signal_process(proc, signal.SIGKILL)
        try:
            proc.wait(timeout=2.0)
        except Exception:
            pass

    @staticmethod
    def _signal_process(proc: subprocess.Popen[bytes], sig: int) -> None:
        if proc.poll() is not None:
            return
        if os.name == "posix":
            try:
                os.killpg(os.getpgid(proc.pid), sig)
                return
            except (ProcessLookupError, OSError):
                pass
        try:
            proc.send_signal(sig)
        except Exception:
            pass

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
