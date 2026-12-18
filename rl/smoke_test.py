#!/usr/bin/env python3
"""Phase 2 smoke test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/smoke_test.py --port 5555 --steps 100

The script sends STEP 0, prints observations, and sends CLOSE at the end.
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port())
    parser.add_argument("--steps", type=int, default=100)
    parser.add_argument("--action", type=int, default=0)
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    args = parser.parse_args()

    if args.steps < 1:
        parser.error("--steps must be at least 1")

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    sock.settimeout(args.io_timeout)
    reader = sock.makefile("rb")
    first_obs = None
    last_obs = None

    try:
        for step in range(args.steps):
            sock.sendall(f"STEP {args.action}\n".encode("utf-8"))
            line = reader.readline()
            if not line:
                raise RuntimeError(f"connection closed while waiting for observation at step {step}")
            message = json.loads(line.decode("utf-8"))
            if "obs" not in message:
                raise RuntimeError(f"response missing obs field: {message}")
            obs = message["obs"]
            if first_obs is None:
                first_obs = obs
            last_obs = obs
            if step < 5 or step == args.steps - 1 or (step + 1) % 10 == 0:
                print(f"step {step}: obs={obs}")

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
