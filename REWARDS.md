# Rogue Legacy RL Rewards & Losses

Source of truth: `RogueCastle/src/RL/RLRewardConfig.cs`

The total reward for each agent `STEP` is the sum of every component below and is sent to Python as `reward`; the per-step components are sent in `info.reward_breakdown` (same JSON keys as in the table).

| Component / key | Type | Value | When it fires |
|---|---:|---:|---|
| `damage_dealt` | **Reward** | **+0.01 per HP** (0.01 × HP actually removed from an enemy) | Player melee or player-owned projectile actually reduces an enemy's health. Training-dummy hits and hits inside the starting hub/level-up rooms are excluded. |
| `damage_taken` | **Loss** | **-0.02 per HP** (e.g. -0.40 for 20 HP lost) | Player actually loses health from enemy/hazard damage. God-mode hits are not recorded. |
| `gold` | **Reward** | **+0.001 per gold** (e.g. +0.01 for 10 gold) | Gold is collected; uses the final gold amount after bonuses. |
| `room` | **Reward** | **+5.0 per new room** | First discovery of a new unique room during the episode. Each room pays only once per episode; revisiting it gives no `room` reward. Starting hub / castle level-up rooms (`StartingRoomObj`, `Start`, or `LevelType.NONE`) are excluded. |
| `death` | **Loss** | **-10.0**, once per episode | Player dies. Episode terminates with `done=true`; the death penalty is latched and not repeated on later steps. |
| `backtrack` | **Loss** | **-100.0 per revisit** | Re-entering the first castle room containing the last-boss door (`CastleEntranceRoomObj` / `CastleEntrance`) after it has already been visited in the episode. Each revisit fires again. |
| `room_loop` | **Loss** | **-10.0 × previous visits** to that room | Re-entering any other previously visited rewardable room: 1st revisit -10, 2nd revisit -20, 3rd -30, etc. (room visit counts reset each episode). |
| `step_penalty` | **Loss** | **-0.001 per agent STEP** | Every counted `STEP` observation (not `RESET` observations). |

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
  + step_penalty
```

## Termination / truncation limits

| Setting | Value | Meaning |
|---|---:|---|
| `MaxEpisodeSteps` | `5000` | `truncated=true` when `episode_step >= 5000` |
| `StuckStepLimit` | `300` | `truncated=true` after 300 consecutive counted steps with no meaningful movement and no reward events |
| `StuckPositionEpsilon` | `1.0` world unit | Player movement must exceed this distance to reset stuck progress |
| `done` | player death | `done=true` when the player dies |

Stuck/max-step truncation has no extra terminal penalty beyond the accumulated step penalties and other events; it latches until `RESET`.

## Where to see them live

- **JSON protocol:** `info.reward_breakdown` on every response (`reset` response has all zeros).
- **Dear ImGui reward window:** enabled by default during training/evaluation; disable with `--no-imgui`.
- **Manual play ledger file:** `RL_REWARD_LOG=/tmp/rewards.log` when launching the game manually.
- **TensorBoard scalar curves:** `rollout/ep_rew_mean`, `rollout/ep_len_mean`, plus component totals in recorded episodes.

## Tuning

All values live in `RogueCastle/src/RL/RLRewardConfig.cs`:

```csharp
DamageDealtPerHp          = 0.01f;   // reward per HP dealt
DamageTakenPerHp          = 0.02f;   // loss per HP taken
GoldPerUnit               = 0.001f;  // reward per gold
RoomEnteredReward         = 5.0f;    // new room discovery reward
DeathPenalty              = 10.0f;   // death loss
CastleEntranceRevisitPenalty = 100.0f; // backtrack loss
RoomRevisitPenalty        = 10.0f;   // base room-loop loss (multiplied by previous visits)
StepPenalty               = 0.001f;  // per-step loss
MaxEpisodeSteps           = 5000;
StuckStepLimit            = 300;
StuckPositionEpsilon      = 1.0f;
```
