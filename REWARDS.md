# Rogue Legacy RL Rewards & Losses

Source of truth: `RogueCastle/src/RL/RLRewardConfig.cs`

The total reward for each agent `STEP` is the sum of every component below and is sent to Python as `reward`; the per-step components are sent in `info.reward_breakdown` (same JSON keys as in the table).

| Component / key | Type | Value | When it fires |
|---|---:|---:|---|
| `damage_dealt` | **Reward** | **+0.01 per HP** (0.01 × HP actually removed from an enemy) | Player melee or player-owned projectile actually reduces an enemy's health. Training-dummy hits and hits inside the starting hub/level-up rooms are excluded. |
| `damage_taken` | **Loss** | **-0.5 per HP** (e.g. -10.0 for 20 HP lost, -50.0 for all 100 HP) | Player actually loses health from enemy/hazard damage. God-mode hits are not recorded. |
| `gold` | **Reward** | **+0.01 per gold** (e.g. +0.10 for 10 gold) | Gold is collected; uses the final gold amount after bonuses. |
| `room` | **Reward** | **+5.0 per new room** | First discovery of a new unique room during the episode. Each room pays only once per episode; revisiting it gives no `room` reward. Starting hub / castle level-up rooms (`StartingRoomObj`, `Start`, or `LevelType.NONE`) are excluded. |
| `death` | **Loss** | **-10.0**, once per episode | Player dies. Episode terminates with `done=true`; the death penalty is latched and not repeated on later steps. |
| `backtrack` | **Loss** | **-100.0 per revisit** | Re-entering the first castle room containing the last-boss door (`CastleEntranceRoomObj` / `CastleEntrance`) after it has already been visited in the episode. Each revisit fires again. |
| `room_loop` | **Loss** | **-10.0 × previous visits** to that room | Re-entering any other previously visited rewardable room: 1st revisit -10, 2nd revisit -20, 3rd -30, etc. (room visit counts reset each episode). |
| `progress` | **Reward** | **+0.005 per new furthest-right step in the current room** | Fires only when the living player advances more than `0.25` world units past the furthest-right `X` already reached in the current room. Moving left, pacing, and left/right oscillation over covered ground give zero progress and do not reset `stuck_steps`. Tracks reset when entering a different room. |
| `step_penalty` | **Loss** | **-0.01 per agent STEP** | Every counted `STEP` observation (not `RESET` observations). |
| `stuck` | **Loss** | **-30.0 once per episode** | Applied when `stuck_steps` reaches `300` without new forward progress or reward events (standing still or looping over covered ground); truncates the episode. Latched once per episode. |

## Total formula

```text
reward =
    damage_dealt
  + damage_taken
  + gold
  + room
  + death
  + backtrack
  + room_loop
  + progress
  + step_penalty
  + stuck
```

## Termination / truncation limits

| Setting | Value | Meaning |
|---|---:|---|
| `MaxEpisodeSteps` | `5000` | `truncated=true` when `episode_step >= 5000` |
| `StuckStepLimit` | `300` | `truncated=true` after 300 consecutive counted steps with no new forward progress (new furthest-right advance in the room) and no reward events; applies one-time `stuck=-30.0` |
| `done` | player death | `done=true` when the player dies |

Stuck truncation applies `-30.0` once (`info.reward_breakdown.stuck`) in addition to accumulated step penalties/progress rewards; max-step truncation has no extra terminal penalty. Both latch until `RESET`. In `stuck_steps`, only new forward progress (new room-level furthest-right `X` beyond `ProgressPositionEpsilon`) or a reward event resets the counter; pacing or oscillating in place never does.

## Where to see them live

- **JSON protocol:** `info.reward_breakdown` on every response (`reset` response has all zeros).
- **Dear ImGui reward window:** opt-in via `--imgui` during training/evaluation (off by default; `--no-imgui` is accepted).
- **Manual play ledger file:** `RL_REWARD_LOG=/tmp/rewards.log` when launching the game manually.
- **TensorBoard scalar curves:** `rollout/ep_rew_mean`, `rollout/ep_len_mean`, plus component totals in recorded episodes.

## Tuning

All values live in `RogueCastle/src/RL/RLRewardConfig.cs`:

```csharp
DamageDealtPerHp          = 0.01f;   // reward per HP dealt
DamageTakenPerHp          = 0.5f;    // loss per HP taken
GoldPerUnit               = 0.01f;  // reward per gold
RoomEnteredReward         = 5.0f;    // new room discovery reward
DeathPenalty              = 10.0f;   // death loss
CastleEntranceRevisitPenalty = 100.0f; // backtrack loss
RoomRevisitPenalty        = 10.0f;   // base room-loop loss (multiplied by previous visits)
StepPenalty               = 0.01f;   // per-step loss
ProgressRewardPerStep     = 0.005f;  // reward for new furthest-right progress in the room
ProgressPositionEpsilon   = 0.25f;   // minimum new furthest-right gain (world units)
StuckPenalty              = 30.0f;   // one-time penalty when stuck truncation triggers
MaxEpisodeSteps           = 5000;
StuckStepLimit            = 300;
```
