#!/usr/bin/env python3
"""Phase 7 reward and termination test for the Rogue Legacy 1 TCP bridge.

Start the game with RL_AI=1 RL_NO_RENDER=1 (and a matching RL_PORT) first:
    RL_AI=1 RL_PORT=5555 RL_NO_RENDER=1 RL_FRAME_SKIP=4 \
      mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
    python3 rl/reward_test.py --port 5555

The script verifies:
  - RESET response has zero reward/breakdown, episode_step=0, truncated=false.
  - Every counted step has -0.01 step penalty; +0.005 progress is paid only for
    new furthest-right progress in the current room (not pacing/oscillation).
  - Stuck truncation after 300 steps with no new forward progress or events applies -30 stuck penalty once, latching until RESET.
  - Moving left or returning to previously covered x pays zero progress and does not reset stuck_steps.
  - Room entry +5.0, damage dealt +0.01/HP, gold +0.01/gold, damage taken
    -0.05/HP fire at the right time on a deterministic seed=14345 run.
  - Death -10.0 fires once on the death step, done=true persists, and RESET
    clears the episode/death state.
  - Back-and-forth oscillation over covered ground does not pay progress or reset
    stuck_steps; it truncates via stuck_steps=300 with the -30 stuck penalty.
"""

import argparse
import json
import math
import os
import random
import socket
import sys
import time

BREAKDOWN_KEYS = (
    "damage_dealt",
    "damage_taken",
    "gold",
    "room",
    "death",
    "backtrack",
    "room_loop",
    "progress",
    "step_penalty",
    "stuck",
)
STEP_PENALTY = -0.01
TOL = 1e-4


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


def get_breakdown(msg, label):
    info = msg.get("info")
    if not isinstance(info, dict):
        raise RuntimeError(f"{label}: missing info object")
    breakdown = info.get("reward_breakdown")
    if not isinstance(breakdown, dict):
        raise RuntimeError(f"{label}: missing info.reward_breakdown")
    for key in BREAKDOWN_KEYS:
        if key not in breakdown:
            raise RuntimeError(f"{label}: breakdown missing {key}: {breakdown}")
        value = breakdown[key]
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise RuntimeError(f"{label}: invalid breakdown[{key}]={value!r}")
    return info, breakdown


def check_message(msg, label, obs_len, counted_step=True):
    if len(msg["obs"]) != obs_len:
        raise RuntimeError(f"{label}: obs length changed: {len(msg['obs'])} != {obs_len}")
    reward = msg.get("reward")
    if not isinstance(reward, (int, float)) or not math.isfinite(reward):
        raise RuntimeError(f"{label}: invalid reward {reward!r}")
    if not isinstance(msg.get("done"), bool):
        raise RuntimeError(f"{label}: done is not bool: {msg.get('done')!r}")
    if not isinstance(msg.get("truncated"), bool):
        raise RuntimeError(f"{label}: truncated is not bool: {msg.get('truncated')!r}")
    info, breakdown = get_breakdown(msg, label)
    total = sum(breakdown[k] for k in BREAKDOWN_KEYS)
    if abs(total - reward) > TOL:
        raise RuntimeError(f"{label}: reward {reward} != breakdown sum {total} ({breakdown})")
    if not isinstance(info.get("episode_step"), int) or not isinstance(info.get("stuck_steps"), int):
        raise RuntimeError(f"{label}: missing/invalid episode_step or stuck_steps: {info}")

    if counted_step:
        if abs(breakdown["step_penalty"] - STEP_PENALTY) > 1e-6:
            raise RuntimeError(
                f"{label}: counted step penalty {breakdown['step_penalty']} != {STEP_PENALTY}"
            )
        if info["episode_step"] < 1 or info["stuck_steps"] < 0:
            raise RuntimeError(f"{label}: invalid episode counters: {info}")
    else:
        if abs(reward) > 1e-9:
            raise RuntimeError(f"{label}: RESET reward should be 0, got {reward}")
        for key in BREAKDOWN_KEYS:
            if abs(breakdown[key]) > 1e-9:
                raise RuntimeError(f"{label}: RESET breakdown[{key}] should be 0: {breakdown}")
        if msg["done"] or msg["truncated"]:
            raise RuntimeError(
                f"{label}: RESET should be live: done={msg['done']} truncated={msg['truncated']}"
            )
        if info["episode_step"] != 0 or info["stuck_steps"] != 0:
            raise RuntimeError(f"{label}: RESET did not clear step counters: {info}")

    # Sign and scaling sanity for every nonzero component.
    if breakdown["damage_dealt"] < 0:
        raise RuntimeError(f"{label}: negative damage_dealt reward {breakdown}")
    if breakdown["damage_taken"] > 0:
        raise RuntimeError(f"{label}: positive damage_taken reward {breakdown}")
    if breakdown["gold"] < 0 or breakdown["room"] < 0 or breakdown["death"] > 0:
        raise RuntimeError(f"{label}: wrong sign in breakdown {breakdown}")
    if breakdown["backtrack"] > 0:
        raise RuntimeError(f"{label}: positive backtrack penalty {breakdown}")
    if breakdown["room_loop"] > 0:
        raise RuntimeError(f"{label}: positive room_loop penalty {breakdown}")
    if breakdown["progress"] < 0:
        raise RuntimeError(f"{label}: negative progress reward {breakdown}")
    if breakdown["stuck"] > 0:
        raise RuntimeError(f"{label}: positive stuck penalty {breakdown}")
    weight_checks = (
        ("damage_dealt", 0.01, label),
        ("damage_taken", -0.05, label),
        ("gold", 0.01, label),
        ("room", 5.0, label),
        ("backtrack", -100.0, label),
        ("room_loop", -10.0, label),
        ("progress", 0.005, label),
        ("stuck", -30.0, label),
    )
    for key, weight, _ in weight_checks:
        units = round(breakdown[key] / weight)
        if abs(breakdown[key] - units * weight) > 1e-4:
            raise RuntimeError(
                f"{label}: breakdown[{key}]={breakdown[key]} not a multiple of {weight}: {breakdown}"
            )
    if abs(breakdown["death"]) > 1e-9 and abs(breakdown["death"] + 10.0) > TOL:
        raise RuntimeError(f"{label}: unexpected death reward {breakdown['death']}")
    return info, breakdown


def reset_and_check(bridge, seed, obs_len):
    msg = bridge.reset(seed)
    if obs_len is None:
        obs_len = len(msg["obs"])
    check_message(msg, f"RESET {seed}", obs_len, counted_step=False)
    if msg["obs"][4] <= 0:
        raise RuntimeError(f"RESET {seed}: player not alive: {msg['obs'][:12]}")
    return msg, obs_len


def wait_controllable(bridge, obs_len):
    for i in range(120):
        msg = bridge.step(0)
        check_message(msg, f"wait step {i}", obs_len, counted_step=True)
        if msg["obs"][4] > 0 and msg.get("info", {}).get("locked") is False:
            return msg
    raise RuntimeError("player never became controllable")


def test_stuck_truncation(bridge, obs_len):
    _, obs_len = reset_and_check(bridge, 12345, obs_len)
    wait_controllable(bridge, obs_len)

    msg = None
    for i in range(60):
        msg = bridge.step(0)
        info, _ = check_message(msg, f"stuck idle {i}", obs_len, counted_step=True)
        if info["stuck_steps"] <= 0:
            raise RuntimeError(f"stuck_steps did not grow while idling: {info}")
    stuck_before_move = info["stuck_steps"]
    if stuck_before_move < 50:
        raise RuntimeError(f"expected >=50 stuck steps before moving, got {stuck_before_move}")

    moved = False
    for i in range(4):
        msg = bridge.step(2)
        info, _ = check_message(msg, f"stuck move {i}", obs_len, counted_step=True)
        if info["stuck_steps"] == 0:
            moved = True
            break
    if not moved:
        raise RuntimeError("moving right did not reset stuck_steps to 0")

    # RL: moving back and returning without reaching a new furthest-right point
    # must not pay progress reward or reset the stuck timer.
    before_oscillation = msg["obs"][0]
    for i in range(5):
        msg = bridge.step(1)
        info, breakdown = check_message(msg, f"osc left {i}", obs_len, counted_step=True)
        if breakdown["progress"] != 0:
            raise RuntimeError(
                f"osc left {i}: moving left awarded progress {breakdown['progress']}"
            )
    for i in range(3):
        msg = bridge.step(2)
        info, breakdown = check_message(msg, f"osc right {i}", obs_len, counted_step=True)
        if msg["obs"][0] >= before_oscillation:
            raise RuntimeError(
                f"osc right {i}: test overshot previous furthest x "
                f"({msg['obs'][0]} >= {before_oscillation})"
            )
        if breakdown["progress"] != 0:
            raise RuntimeError(
                f"osc right {i}: revisiting x awarded progress {breakdown['progress']}"
            )

    truncated_at = None
    for i in range(400):
        msg = bridge.step(0)
        label = f"stuck wait {i}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if msg["truncated"]:
            if info["stuck_steps"] != 300:
                raise RuntimeError(
                    f"{label}: truncated at stuck_steps={info['stuck_steps']} instead of 300"
                )
            if breakdown["room"] != 0 or breakdown["death"] != 0:
                raise RuntimeError(f"{label}: unexpected event at stuck truncation: {breakdown}")
            if abs(breakdown["stuck"] + 30.0) > TOL:
                raise RuntimeError(f"{label}: stuck penalty {breakdown['stuck']} != -30.0")
            truncated_at = info["episode_step"]
            break
        if info["stuck_steps"] >= 300:
            raise RuntimeError(f"{label}: stuck_steps={info['stuck_steps']} but truncated=false")
    if truncated_at is None:
        raise RuntimeError("episode did not truncate after 300 stuck steps")

    msg = bridge.step(0)
    info, _ = check_message(msg, "stuck latch", obs_len, counted_step=True)
    if not msg["truncated"] or info["stuck_steps"] != 301:
        raise RuntimeError(f"stuck truncation did not latch: {info} truncated={msg['truncated']}")
    if msg["done"]:
        raise RuntimeError("stuck truncation set done=true unexpectedly")

    msg, _ = reset_and_check(bridge, 12345, obs_len)
    if msg["truncated"] or msg["done"]:
        raise RuntimeError("RESET did not clear stuck truncation")
    print(
        f"stuck: OK truncated at episode_step={truncated_at} "
        f"(stuck_steps=300, latched, cleared by RESET)"
    )
    return obs_len


def nearest_enemy(obs):
    best = None
    best_dist = None
    for idx in range(5):
        entry = obs[12 + 4 * idx:16 + 4 * idx]
        if entry[2] <= 0:
            continue
        dist = entry[0] * entry[0] + entry[1] * entry[1]
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best = entry
    return best


def test_room_and_combat_rewards(bridge, obs_len):
    seed = 14345
    _, obs_len = reset_and_check(bridge, seed, obs_len)
    wait_controllable(bridge, obs_len)

    room_entries = []
    msg = None
    for i in range(350):
        action = 6 if i % 2 == 0 else 2
        msg = bridge.step(action)
        label = f"room route {i} action={action}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if breakdown["room"] > 0:
            if abs(breakdown["room"] - 5.0) > TOL:
                raise RuntimeError(f"{label}: room reward {breakdown['room']} != 5.0")
            room_entries.append((info["episode_step"], breakdown["room"], msg["reward"]))
            print(
                f"room entry #{len(room_entries)}: step={info['episode_step']} "
                f"room={breakdown['room']:.4f} reward={msg['reward']:.6f}"
            )
            if len(room_entries) >= 2:
                break
    if len(room_entries) < 2:
        raise RuntimeError(f"expected 2 room entries to reach combat room, got {room_entries}")
    if msg["done"] or msg["truncated"]:
        raise RuntimeError("unexpected termination while walking to combat room")

    # Approach the deterministic skeleton in this room.
    for i in range(150):
        dx, dy, hp, enemy_type = msg["obs"][12:16]
        if hp <= 0 or abs(dx) < 0.03:
            break
        msg = bridge.step(2 if dx > 0 else 1)
        check_message(msg, f"approach {i}", obs_len, counted_step=True)
    else:
        raise RuntimeError("did not approach the skeleton in the combat room")

    first_damage_dealt = None
    first_gold = None
    first_damage_taken = None
    last_action = None
    last_target_x = None
    for k in range(120):
        obs = msg["obs"] if msg is not None else None
        if obs is None:
            raise RuntimeError("internal: missing observation before combat loop")
        target = nearest_enemy(obs)
        if target is not None:
            last_target_x = obs[0] + target[0]
        if target is not None and abs(target[0]) < 0.05:
            if last_action == 11:
                action = 0
            elif obs[8] > 0.5:
                action = 4 if k % 5 != 4 else 11
            else:
                action = 0
        elif last_target_x is not None:
            err = last_target_x - obs[0]
            if k % 3 == 0:
                action = 2 if err > 0.002 else (1 if err < -0.002 else 0)
            else:
                action = 0
        elif target is not None:
            action = 2 if target[0] > 0 else 1
        else:
            action = 0

        msg = bridge.step(action)
        last_action = action
        label = f"combat {k} action={action}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if breakdown["damage_dealt"] > 0 and first_damage_dealt is None:
            first_damage_dealt = (k, breakdown["damage_dealt"], info["episode_step"])
            print(
                f"damage_dealt: step={info['episode_step']} "
                f"reward={breakdown['damage_dealt']:.4f}"
            )
        if breakdown["gold"] > 0 and first_gold is None:
            first_gold = (k, breakdown["gold"], info["episode_step"])
            print(f"gold: step={info['episode_step']} reward={breakdown['gold']:.4f}")
        if breakdown["damage_taken"] < 0 and first_damage_taken is None:
            first_damage_taken = (k, breakdown["damage_taken"], info["episode_step"])
            print(
                f"damage_taken: step={info['episode_step']} "
                f"reward={breakdown['damage_taken']:.4f}"
            )
        if msg["done"] or msg["truncated"]:
            raise RuntimeError(
                f"{label}: unexpected termination done={msg['done']} truncated={msg['truncated']}"
            )
        if first_damage_dealt and first_gold and first_damage_taken:
            break

    if first_damage_dealt is None:
        raise RuntimeError("damage_dealt reward never fired")
    if first_gold is None:
        raise RuntimeError("gold reward never fired")
    if first_damage_taken is None:
        raise RuntimeError("damage_taken reward never fired")
    if abs(first_damage_dealt[1] - 0.25) > TOL:
        raise RuntimeError(
            f"first damage_dealt reward {first_damage_dealt[1]} != 0.25 (25 HP * 0.01)"
        )
    if abs(first_gold[1] - 0.1) > TOL:
        raise RuntimeError(f"first gold reward {first_gold[1]} != 0.1 (10 gold * 0.01)")
    if abs(first_damage_taken[1] + 1.0) > TOL:
        raise RuntimeError(
            f"first damage_taken reward {first_damage_taken[1]} != -1.0 (-20 HP * 0.05)"
        )
    print("room/combat rewards: OK")
    return obs_len


def test_death_reward(bridge, obs_len):
    seed = 12345
    _, obs_len = reset_and_check(bridge, seed, obs_len)
    wait_controllable(bridge, obs_len)

    rng = random.Random(1)
    died_at = None
    death_breakdown = None
    death_step = None
    for step in range(2000):
        action = rng.choice([2, 6, 6, 8, 4, 3, 5, 7, 9, 0, 10, 11, 2, 6, 8])
        msg = bridge.step(action)
        label = f"death run step {step} action={action}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if msg["done"]:
            if msg["obs"][4] > 0:
                raise RuntimeError(f"{label}: done=true but hp_fraction={msg['obs'][4]}")
            if abs(breakdown["death"] + 10.0) > TOL:
                raise RuntimeError(f"{label}: death reward {breakdown['death']} != -10.0")
            if breakdown["damage_taken"] > 0:
                raise RuntimeError(f"{label}: wrong damage_taken sign: {breakdown}")
            died_at = step
            death_breakdown = dict(breakdown)
            death_step = info["episode_step"]
            break
    if died_at is None:
        raise RuntimeError("player did not die within 2000 steps")
    print(f"death: step={died_at} episode_step={death_step} breakdown={death_breakdown}")

    for i in range(2):
        msg = bridge.step(0)
        label = f"post-death {i}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if not msg["done"]:
            raise RuntimeError(f"{label}: done did not persist")
        if abs(breakdown["death"]) > 1e-9:
            raise RuntimeError(f"{label}: death penalty latched/repeated: {breakdown}")
        if msg["truncated"]:
            raise RuntimeError(f"{label}: unexpected truncation after death")
    print("death latch: OK (done persisted, death reward applied once)")

    msg, obs_len = reset_and_check(bridge, seed, obs_len)
    if msg["done"] or msg["truncated"]:
        raise RuntimeError("RESET after death did not clear done/truncated")
    msg = bridge.step(0)
    info, breakdown = check_message(msg, "post-death reset step", obs_len, counted_step=True)
    if msg["done"] or abs(breakdown["death"]) > 1e-9:
        raise RuntimeError(f"RESET did not clear death state: done={msg['done']} {breakdown}")
    print("reset-after-death: OK")
    return obs_len


def test_oscillation_loop_truncation(bridge, obs_len):
    _, obs_len = reset_and_check(bridge, 12345, obs_len)
    wait_controllable(bridge, obs_len)
    truncated_at = None
    last_msg = None
    for k in range(1000):
        action = 2 if (k % 4) < 2 else 1
        msg = bridge.step(action)
        last_msg = msg
        label = f"oscillation {k} action={action}"
        info, breakdown = check_message(msg, label, obs_len, counted_step=True)
        if msg["done"]:
            raise RuntimeError(f"{label}: player died during oscillation")
        if msg["truncated"]:
            if info["episode_step"] >= 1000:
                raise RuntimeError(
                    f"{label}: oscillation survived to episode_step={info['episode_step']}"
                )
            if info["stuck_steps"] != 300:
                raise RuntimeError(
                    f"{label}: oscillation truncated at stuck_steps={info['stuck_steps']} instead of 300"
                )
            if breakdown["death"] != 0 or breakdown["room"] != 0:
                raise RuntimeError(f"{label}: unexpected event at loop truncation: {breakdown}")
            if abs(breakdown["stuck"] + 30.0) > TOL:
                raise RuntimeError(f"{label}: loop stuck penalty {breakdown['stuck']} != -30.0")
            truncated_at = info["episode_step"]
            break
    if truncated_at is None:
        raise RuntimeError(
            "oscillation loop did not truncate within 1000 steps "
            f"(stuck_steps={last_msg['info'].get('stuck_steps') if last_msg else None})"
        )

    msg = bridge.step(1)
    info, breakdown = check_message(msg, "oscillation latch", obs_len, counted_step=True)
    if not msg["truncated"] or msg["done"]:
        raise RuntimeError(
            f"loop truncation did not latch cleanly: truncated={msg['truncated']} info={info}"
        )
    if abs(breakdown["stuck"]) > 1e-9:
        raise RuntimeError(f"loop stuck penalty applied more than once: {breakdown}")

    msg, _ = reset_and_check(bridge, 12345, obs_len)
    if msg["truncated"] or msg["done"]:
        raise RuntimeError("RESET did not clear loop truncation")
    print(
        f"oscillation loop: OK truncated at episode_step={truncated_at} "
        "(stuck_steps=300, latched, cleared by RESET)"
    )
    return obs_len


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port())
    parser.add_argument("--connect-timeout", type=float, default=30.0)
    parser.add_argument("--io-timeout", type=float, default=60.0)
    args = parser.parse_args()

    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    bridge = Bridge(sock, args.io_timeout)
    try:
        obs_len = None
        obs_len = test_stuck_truncation(bridge, obs_len)
        obs_len = test_room_and_combat_rewards(bridge, obs_len)
        obs_len = test_death_reward(bridge, obs_len)
        obs_len = test_oscillation_loop_truncation(bridge, obs_len)
        print(f"all reward/termination checks passed (obs_len={obs_len})")
        bridge.close()
        print("server closed connection cleanly")
    except Exception as exc:
        print(f"reward test failed: {exc}", file=sys.stderr)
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
