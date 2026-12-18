#!/usr/bin/env python3
"""Smoke/performance test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/smoke_test.py --port 5555 --steps 100

By default the script sends STEP 0 for every step. Use --warmup-ready to send
untimed STEP 0 commands until loading and the starting-room intro finish before
measuring steps/second. Pass --frame-skip to match the game's RL_FRAME_SKIP so
the script can also report game updates/second.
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


def default_frame_skip():
    try:
        return int(os.environ.get("RL_FRAME_SKIP", "4"))
    except ValueError:
        return 4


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


def request_step(sock, reader, action):
    sock.sendall(f"STEP {action}\n".encode("utf-8"))
    line = reader.readline()
    if not line:
        raise RuntimeError(f"connection closed while waiting for observation (action {action})")
    message = json.loads(line.decode("utf-8"))
    if "obs" not in message:
        raise RuntimeError(f"response missing obs field: {message}")
    return message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port())
    parser.add_argument("--steps", type=int, default=100)
    parser.add_argument("--action", type=int, default=0)
    parser.add_argument("--frame-skip", type=int, default=default_frame_skip())
    parser.add_argument("--warmup-ready", action="store_true",
                        help="send untimed STEP 0 until the player is loaded and unlocked")
    parser.add_argument("--warmup-timeout", type=float, default=30.0)
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    args = parser.parse_args()

    if args.steps < 1:
        parser.error("--steps must be at least 1")
    if args.frame_skip < 1:
        parser.error("--frame-skip must be at least 1")

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    sock.settimeout(args.io_timeout)
    reader = sock.makefile("rb")
    first_obs = None
    last_obs = None
    elapsed = 0.0

    try:
        if args.warmup_ready:
            deadline = time.monotonic() + args.warmup_timeout
            warmup_steps = 0
            ready = False
            while time.monotonic() < deadline:
                warmup_steps += 1
                message = request_step(sock, reader, 0)
                obs = message["obs"]
                info = message.get("info", {})
                if obs[1] != 1 and info.get("locked") is False:
                    request_step(sock, reader, 0)
                    warmup_steps += 1
                    print(f"warmup: ready after {warmup_steps} steps")
                    ready = True
                    break
            if not ready:
                raise RuntimeError(f"player did not become ready within {args.warmup_timeout:.1f}s")

        started = time.monotonic()
        for step in range(args.steps):
            message = request_step(sock, reader, args.action)
            obs = message["obs"]
            if first_obs is None:
                first_obs = obs
            last_obs = obs
            if step < 5 or step == args.steps - 1 or (step + 1) % 10 == 0:
                print(f"step {step}: obs={obs}")
        elapsed = time.monotonic() - started

        steps_per_sec = args.steps / elapsed if elapsed > 0 else 0.0
        updates_per_sec = steps_per_sec * args.frame_skip
        print(
            f"timing: {args.steps} steps in {elapsed:.3f}s = "
            f"{steps_per_sec:.2f} steps/s "
            f"(frame_skip={args.frame_skip}, {updates_per_sec:.2f} updates/s)"
        )

        sock.sendall(b"CLOSE\n")
        print(f"sent CLOSE after {args.steps} steps; first_obs={first_obs} last_obs={last_obs}")

        sock.settimeout(5.0)
        trailing = reader.readline()
        if trailing:
            print(f"unexpected response after CLOSE: {trailing!r}")
        else:
            print("server closed connection cleanly")
    except Exception as exc:
        print(f"smoke test failed: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            reader.close()
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
