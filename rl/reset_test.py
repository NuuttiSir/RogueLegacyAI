#!/usr/bin/env python3
"""Phase 5 reset stress test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/reset_test.py --port 5555 --resets 200

The script verifies same-seed determinism, then loops RESET <seed> followed by
random actions between resets, checks every observation, and sends CLOSE.
Optionally pass --pid <game pid> to print game RSS before/after.
"""

import argparse
import json
import os
import random
import socket
import sys
import time


def default_port():
    try:
        return int(os.environ.get("RL_PORT", "5555"))
    except ValueError:
        return 5555


def connect_with_retry(host, port, timeout):
    deadline = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            return socket.create_connection((host, port), timeout=5.0)
        except OSError as exc:
            last_error = exc
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"could not connect to {host}:{port} within {timeout:.1f}s: {last_error}"
                ) from last_error
            time.sleep(0.05)


def rss_kb(pid):
    if not pid:
        return None
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


class Bridge:
    def __init__(self, sock, io_timeout):
        sock.settimeout(io_timeout)
        self.sock = sock
        self.reader = sock.makefile("rb")

    def _read_message(self, label):
        line = self.reader.readline()
        if not line:
            raise RuntimeError(f"connection closed while waiting for response to {label}")
        message = json.loads(line.decode("utf-8"))
        if "obs" not in message:
            raise RuntimeError(f"response missing obs field for {label}: {message}")
        if len(message["obs"]) < 3:
            raise RuntimeError(f"obs too short for {label}: {message}")
        return message

    def step(self, action):
        self.sock.sendall(f"STEP {action}\n".encode("utf-8"))
        return self._read_message(f"STEP {action}")

    def reset(self, seed):
        self.sock.sendall(f"RESET {seed}\n".encode("utf-8"))
        return self._read_message(f"RESET {seed}")

    def close(self):
        self.sock.sendall(b"CLOSE\n")
        self.sock.settimeout(5.0)
        trailing = self.reader.readline()
        if trailing:
            raise RuntimeError(f"unexpected response after CLOSE: {trailing!r}")
        try:
            self.reader.close()
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port())
    parser.add_argument("--resets", type=int, default=200)
    parser.add_argument("--steps", type=int, default=30,
                        help="random STEP actions between resets")
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--rng-seed", type=int, default=2026)
    parser.add_argument("--pid", type=int, default=0,
                        help="optional game process id for RSS logging")
    parser.add_argument("--rss-warmup", type=int, default=20,
                        help="reset count after which RSS baseline is taken")
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    args = parser.parse_args()

    if args.resets < 1:
        parser.error("--resets must be at least 1")
    if args.steps < 0:
        parser.error("--steps must be non-negative")

    rss_start = rss_kb(args.pid)
    if rss_start is not None:
        print(f"rss_start_kb={rss_start} (before initial castle load)")

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    bridge = Bridge(sock, args.io_timeout)
    rss_warmup_kb = None
    observed_done = 0
    obs_len = None
    total_steps = 0
    reset_total = 0.0
    reset_max = 0.0
    step_total = 0.0
    fixed_actions = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                     2, 6, 4, 8, 2, 3, 7, 9, 0, 2, 4, 11, 0, 10]

    try:
        # 1. Same seed + same action sequence should give identical observations.
        determinism_runs = []
        for _ in range(2):
            reset_resp = bridge.reset(args.seed)
            if reset_resp.get("done"):
                raise RuntimeError(f"RESET returned done=true: {reset_resp}")
            if obs_len is None:
                # Python reads observation length from the first RESET response.
                obs_len = len(reset_resp["obs"])
            elif len(reset_resp["obs"]) != obs_len:
                raise RuntimeError(f"obs length changed: {len(reset_resp['obs'])} != {obs_len}")
            run = [reset_resp["obs"]]
            for action in fixed_actions:
                msg = bridge.step(action)
                if len(msg["obs"]) != obs_len:
                    raise RuntimeError(f"obs length changed during determinism run: {len(msg['obs'])} != {obs_len}")
                run.append(msg["obs"])
            determinism_runs.append(run)
        if determinism_runs[0] != determinism_runs[1]:
            diff_idx = next(i for i, (a, b) in enumerate(zip(determinism_runs[0], determinism_runs[1])) if a != b)
            raise RuntimeError(
                f"same-seed runs diverged at sample {diff_idx}: "
                f"{determinism_runs[0][diff_idx]} != {determinism_runs[1][diff_idx]}"
            )
        print(
            f"determinism: OK ({len(fixed_actions) + 1} samples identical, "
            f"seed={args.seed}, obs_len={obs_len}, final_player_obs={determinism_runs[0][-1][:12]})"
        )

        # 2. Loop resets with random actions in between.
        rng = random.Random(args.rng_seed)
        stress_started = time.monotonic()
        for i in range(args.resets):
            seed = args.seed if (i % 4 == 0) else args.seed + (i % 7) * 1000
            t0 = time.monotonic()
            reset_resp = bridge.reset(seed)
            reset_elapsed = time.monotonic() - t0
            reset_total += reset_elapsed
            reset_max = max(reset_max, reset_elapsed)
            if len(reset_resp["obs"]) != obs_len:
                raise RuntimeError(f"reset {i} obs length changed: {len(reset_resp['obs'])} != {obs_len}")
            if reset_resp.get("done"):
                raise RuntimeError(f"reset {i} seed {seed} returned done=true: {reset_resp}")
            # obs[4] is hp_fraction.
            if reset_resp["obs"][4] <= 0:
                raise RuntimeError(f"reset {i} seed {seed} returned dead health: {reset_resp}")

            t1 = time.monotonic()
            for _ in range(args.steps):
                action = rng.randrange(12)
                msg = bridge.step(action)
                if len(msg["obs"]) != obs_len:
                    raise RuntimeError(f"step obs length changed: {len(msg['obs'])} != {obs_len}")
                total_steps += 1
                if msg.get("done"):
                    observed_done += 1
            step_total += time.monotonic() - t1

            if i + 1 == args.rss_warmup:
                rss_warmup_kb = rss_kb(args.pid)

            if (i + 1) % 20 == 0 or i == args.resets - 1:
                elapsed = time.monotonic() - stress_started
                rss = rss_kb(args.pid)
                rss_part = f" rss_kb={rss}" if rss is not None else ""
                print(
                    f"reset {i + 1}/{args.resets}: elapsed={elapsed:.2f}s "
                    f"avg_reset={reset_total / (i + 1):.4f}s steps={total_steps} "
                    f"done_steps={observed_done}{rss_part}"
                )

        bridge.close()
        stress_elapsed = time.monotonic() - stress_started
        rss_end = rss_kb(args.pid)
        if rss_warmup_kb is None:
            rss_warmup_kb = rss_start
        if rss_warmup_kb is not None and rss_end is not None:
            print(
                f"rss_end_kb={rss_end} rss_steady_delta_kb={rss_end - rss_warmup_kb} "
                f"(baseline at reset {min(args.rss_warmup, args.resets)})"
            )
        print(
            f"stress OK: {args.resets} resets, {total_steps} random steps, obs_len={obs_len}, "
            f"done_steps={observed_done}, elapsed={stress_elapsed:.2f}s, "
            f"avg_reset={reset_total / args.resets:.4f}s max_reset={reset_max:.4f}s"
        )
    except Exception as exc:
        print(f"reset test failed: {exc}", file=sys.stderr)
        try:
            bridge.reader.close()
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
