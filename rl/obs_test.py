#!/usr/bin/env python3
"""Phase 6 observation-vector test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 (and a matching RL_PORT) first, then run:
    python3 rl/obs_test.py --port 5555

The script reads the observation length from the first RESET response, validates
normalization/ranges on RESET and STEP observations, and prints player, enemy,
projectile, terrain-grid, and door slices from the documented layout.
"""

import argparse
import json
import math
import os
import socket
import sys
import time

# Documented observation offsets; total length is read from RESET.
PLAYER_END = 12
ENEMY_OFFSET = 12
PROJECTILE_OFFSET = 32
MAP_OFFSET = 52
TERRAIN_OFFSET = MAP_OFFSET
TERRAIN_COLS = 66
TERRAIN_ROWS = 24
ENEMY_MAP_OFFSET = MAP_OFFSET + TERRAIN_COLS * TERRAIN_ROWS
DOOR_OFFSET = MAP_OFFSET + 2 * TERRAIN_COLS * TERRAIN_ROWS  # 3220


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
    parser.add_argument("--drive-steps", type=int, default=80)
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=30.0)
    args = parser.parse_args()

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    bridge = Bridge(sock, args.io_timeout)
    obs_len = None

    def validate(message, label):
        nonlocal obs_len
        obs = message["obs"]
        if obs_len is None:
            obs_len = len(obs)
        if len(obs) != obs_len:
            raise RuntimeError(f"{label}: obs length changed {len(obs)} != {obs_len}")
        if obs_len < PLAYER_END:
            raise RuntimeError(f"{label}: obs too short: {obs_len}")
        for i, value in enumerate(obs):
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                raise RuntimeError(f"{label}: obs[{i}] is not finite: {value}")
            if value < -1.00001 or value > 1.00001:
                raise RuntimeError(f"{label}: obs[{i}] out of [-1,1]: {value}")
        if obs_len >= MAP_OFFSET + 2 * TERRAIN_COLS * TERRAIN_ROWS:
            grid = obs[MAP_OFFSET:MAP_OFFSET + 2 * TERRAIN_COLS * TERRAIN_ROWS]
            if any(value not in (0, 1) for value in grid):
                raise RuntimeError(f"{label}: terrain/enemy map is not binary 0/1")
        return obs

    try:
        reset_msg = bridge.reset(args.seed)
        obs = validate(reset_msg, "RESET")
        print(f"obs_len={obs_len} (read from first RESET response)")
        print(f"player={[round(v, 4) for v in obs[:PLAYER_END]]}")
        if obs_len >= PROJECTILE_OFFSET:
            print(f"nearest_enemy={[round(v, 4) for v in obs[ENEMY_OFFSET:ENEMY_OFFSET + 4]]}")
            print(f"nearest_projectile={[round(v, 4) for v in obs[PROJECTILE_OFFSET:PROJECTILE_OFFSET + 4]]}")
        if obs_len >= DOOR_OFFSET + 16:
            print(f"doors={[round(v, 4) for v in obs[DOOR_OFFSET:DOOR_OFFSET + 16]]}")
        if obs_len >= DOOR_OFFSET:
            terrain = obs[TERRAIN_OFFSET:TERRAIN_OFFSET + TERRAIN_COLS * TERRAIN_ROWS]
            enemies = obs[ENEMY_MAP_OFFSET:ENEMY_MAP_OFFSET + TERRAIN_COLS * TERRAIN_ROWS]
            print(f"terrain_nonzero={sum(1 for v in terrain if v > 0.5)}/{len(terrain)}, "
                  f"enemy_cells={sum(1 for v in enemies if v > 0.5)}")
            for row in range(TERRAIN_ROWS):
                line = ''
                for col in range(TERRAIN_COLS):
                    idx = row * TERRAIN_COLS + col
                    line += 'E' if enemies[idx] > 0.5 else ('#' if terrain[idx] > 0.5 else '.')
                print(f"  {line}")

        # Wait for the starting-room intro to unlock, validating every step.
        for _ in range(100):
            msg = bridge.step(0)
            obs = validate(msg, "warmup STEP")
            if obs[4] > 0.0 and msg.get("info", {}).get("locked") is False:
                break
        else:
            raise RuntimeError("player did not become controllable")

        # Drive into the castle and exercise attack/spell/dash actions.
        actions = [2, 6, 6, 8, 4, 3, 5, 7, 9, 0, 10, 11]
        for step in range(args.drive_steps):
            msg = bridge.step(actions[step % len(actions)])
            validate(msg, f"drive STEP {step}")

        last_obs = validate(msg, "final STEP")
        print(f"drive_steps={args.drive_steps} final_player_obs={[round(v, 3) for v in last_obs[:PLAYER_END]]}")
        print("observation test OK")
        bridge.close()
        print("server closed connection cleanly")
    except Exception as exc:
        print(f"observation test failed: {exc}", file=sys.stderr)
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
