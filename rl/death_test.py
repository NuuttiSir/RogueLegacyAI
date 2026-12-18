#!/usr/bin/env python3
"""Phase 5 death-handling test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/death_test.py --port 5555

The script drives a deterministic random-action run until the player dies,
verifies done=true persists and no game-over flow blocks RESET, then resets
into a fresh live run.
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


class Bridge:
    def __init__(self, sock, io_timeout):
        sock.settimeout(io_timeout)
        self.sock = sock
        self.reader = sock.makefile("rb")

    def _request(self, line):
        self.sock.sendall((line + "\n").encode("utf-8"))
        response = self.reader.readline()
        if not response:
            raise RuntimeError(f"connection closed while waiting for response to {line}")
        message = json.loads(response.decode("utf-8"))
        if "obs" not in message:
            raise RuntimeError(f"response missing obs for {line}: {message}")
        return message

    def step(self, action):
        return self._request(f"STEP {action}")

    def reset(self, seed):
        return self._request(f"RESET {seed}")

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
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--rng-seed", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=2000)
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    args = parser.parse_args()

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    bridge = Bridge(sock, args.io_timeout)

    try:
        # Wait for the starting room intro and controls to unlock.
        for _ in range(100):
            msg = bridge.step(0)
            # obs[4] is hp_fraction (>0 only once the player exists).
            if msg["obs"][4] > 0.0 and msg.get("info", {}).get("locked") is False:
                break
        else:
            raise RuntimeError("player did not become controllable")

        rng = random.Random(args.rng_seed)
        died_at = None
        last_health = msg["obs"][4]
        for step in range(args.max_steps):
            action = rng.choice([2, 6, 6, 8, 4, 3, 5, 7, 9, 0, 10, 11, 2, 6, 8])
            msg = bridge.step(action)
            hp_frac = msg["obs"][4]
            if hp_frac != last_health:
                last_health = hp_frac
                print(f"step {step}: action={action} hp_fraction={hp_frac} player_obs={[round(v, 3) for v in msg['obs'][:12]]} done={msg['done']}")
            if msg.get("done"):
                died_at = step
                break
        if died_at is None:
            raise RuntimeError(f"player did not die within {args.max_steps} steps")

        if msg["obs"][4] > 0:
            raise RuntimeError(f"done=true but hp_fraction is positive: {msg['obs'][:12]}")
        print(f"death: done=true at step {died_at}, player_obs={[round(v, 3) for v in msg['obs'][:12]]}")

        # done must remain true while waiting for RESET.
        for _ in range(2):
            msg = bridge.step(0)
            if not msg.get("done"):
                raise RuntimeError(f"done did not persist after death: {msg}")
        print("death persistence: OK")

        reset_msg = bridge.reset(args.seed)
        if reset_msg.get("done") or reset_msg["obs"][4] <= 0:
            raise RuntimeError(f"RESET after death did not revive player: {reset_msg['obs'][:12]}")
        step_msg = bridge.step(0)
        if step_msg.get("done"):
            raise RuntimeError(f"fresh run after RESET is marked done: {step_msg}")
        print(f"reset-after-death: OK player_obs={[round(v, 3) for v in reset_msg['obs'][:12]]}")

        bridge.close()
        print("server closed connection cleanly")
    except Exception as exc:
        print(f"death test failed: {exc}", file=sys.stderr)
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
