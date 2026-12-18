#!/usr/bin/env python3
"""Phase 3 input injection test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/input_test.py --port 5555

The script verifies that:
  - STEP 2 (right) increases the player's x position,
  - STEP 3 (jump) decreases the player's y position,
  - STEP 4 (attack) starts the player's attack logic set.
"""

import argparse
import json
import os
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

    def step(self, action):
        self.sock.sendall(f"STEP {action}\n".encode("utf-8"))
        line = self.reader.readline()
        if not line:
            raise RuntimeError(f"connection closed while waiting for observation (action {action})")
        message = json.loads(line.decode("utf-8"))
        if "obs" not in message:
            raise RuntimeError(f"response missing obs field: {message}")
        return message

    def close(self):
        self.sock.sendall(b"CLOSE\n")
        self.sock.settimeout(5.0)
        trailing = self.reader.readline()
        if trailing:
            print(f"unexpected response after CLOSE: {trailing!r}")
        else:
            print("server closed connection cleanly")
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
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    parser.add_argument("--max-warmup", type=int, default=100000)
    parser.add_argument("--warmup-timeout", type=float, default=30.0)
    parser.add_argument("--run-steps", type=int, default=20)
    parser.add_argument("--jump-steps", type=int, default=12)
    parser.add_argument("--attack-steps", type=int, default=60)
    args = parser.parse_args()

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    bridge = Bridge(sock, args.io_timeout)
    ok = True

    try:
        # Wait for the castle to load and the starting-room intro to unlock controls.
        ready = False
        last_warmup = None
        warmup_steps = 0
        warmup_deadline = time.monotonic() + args.warmup_timeout
        while warmup_steps < args.max_warmup and time.monotonic() < warmup_deadline:
            warmup_steps += 1
            last_warmup = bridge.step(0)
            obs = last_warmup["obs"]
            info = last_warmup.get("info", {})
            # obs[4] is hp_fraction (>0 only once the player exists); obs[0..1] are normalized x/y.
            if obs[4] > 0.0 and info.get("locked") is False:
                # One extra no-op confirms the player is no longer being auto-moved.
                warmup_steps += 1
                settle = bridge.step(0)
                if abs(settle["obs"][0] - obs[0]) < 0.001:
                    print(f"warmup: ready after {warmup_steps} steps, player_obs={settle['obs'][:12]} info={settle.get('info')}")
                    ready = True
                    break
        if not ready:
            raise RuntimeError(
                f"player did not become controllable within {args.warmup_timeout:.1f}s "
                f"({warmup_steps} warmup steps): {last_warmup}"
            )

        # 1. Move right: x should increase while STEP 2 is repeated.
        start = bridge.step(2)
        start_x = start["obs"][0]
        last = start
        for i in range(1, args.run_steps):
            last = bridge.step(2)
        end_x = last["obs"][0]
        moved_right = end_x > start_x
        ok &= moved_right
        print(f"right: start_x={start_x} end_x={end_x} delta={end_x - start_x:.4f} -> {'OK' if moved_right else 'FAIL'}")
        print(f"  last player_obs={last['obs'][:12]} info={last.get('info')}")

        # 2. Jump: y should decrease (screen coordinates) during STEP 3.
        baseline_y = last["obs"][1]
        min_y = baseline_y
        for i in range(args.jump_steps):
            msg = bridge.step(3)
            y = msg["obs"][1]
            min_y = min(min_y, y)
            if i < 5 or i == args.jump_steps - 1:
                print(f"jump {i}: player_obs={msg['obs'][:12]}")
        jumped = min_y < baseline_y - 0.02
        ok &= jumped
        print(f"jump: baseline_y={baseline_y} min_y={min_y} delta={min_y - baseline_y:.4f} -> {'OK' if jumped else 'FAIL'}")

        # Release and wait for landing before testing the grounded attack.
        landed_y = min_y
        for i in range(90):
            msg = bridge.step(0)
            landed_y = msg["obs"][1]
            if i >= 1 and abs(landed_y - baseline_y) < 0.01:
                break
        print(f"land: y={landed_y} (baseline_y={baseline_y})")

        # 3. Attack: STEP 4 starts the attack; keep stepping so the animation plays.
        attacked = False
        for i in range(args.attack_steps):
            msg = bridge.step(4)
            info = msg.get("info", {})
            frame_attacking = bool(info.get("attack")) or bool(info.get("logic"))
            attacked |= frame_attacking
            print(f"attack {i}: player_obs={[round(v, 4) for v in msg['obs'][:12]]} attack={frame_attacking} info={info}")
        ok &= attacked
        print(f"attack: started={attacked} over {args.attack_steps} steps -> {'OK' if attacked else 'FAIL'}")

        bridge.close()
    except Exception as exc:
        print(f"input test failed: {exc}", file=sys.stderr)
        ok = False
        try:
            bridge.reader.close()
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
