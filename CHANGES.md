# Changes

## 2026-12-19 01:48:03 EET

Branch: `rl-env`  
Commit: `8be880b` — `Prevent progress reward oscillation exploit`

### Summary

- **Progress reward is now bounded to new furthest-right ground in the current room.** Backward motion, pacing, and left/right oscillation pay zero `progress` and do not reset `stuck_steps`; `stuck_steps` only resets on new forward progress or a reward event. This removes the twitch-loop reward exploit (`+0.005` every step while pacing). See `REWARDS.md`.
- **Added `train.py --ent-coef`** (default `0.0`) passed to PPO / applied on resume, to make entropy regularization easy to test against premature action collapse. Documented a `--vary-seeds --ent-coef 0.005` retrain recipe in `howtorun.md`.
- **Updated `rl/reward_test.py`**: moving left or returning over covered ground must pay zero progress; the old 2-right/2-left loop now truncates via `stuck_steps=300` with `-30` instead of surviving to max steps.
- Fixed `REWARDS.md` ImGui wording to reflect opt-in `--imgui` default off (and updated `optimization.md` loop notes).

### Verification performed

- C# build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- `rl/reward_test.py --port 5677`: all checks pass; stuck truncation at `episode_step=377`; oscillation loop now truncates at `episode_step=318` (`stuck_steps=300`, `stuck=-30.0`, latched and cleared by RESET); room/combat/death checks pass.
- Smoke-trained `--n-envs 2 --total-timesteps 2048 --no-watch --vary-seeds --ent-coef 0.01` to `/tmp/loopfix_ckpt`: exit 0, final/best checkpoints saved, `ent_coef` accepted.

## 2026-12-19 01:18:50 EET

Branch: `rl-env`  
Commit: `5e4ec56` — `Add playback speed multiplier for rendered evaluation`

### Summary

Reverted the headless evaluation change and instead added a rendered playback speed option:
- `evaluate.py --speed 2` plays the visible game at 2× real-time; `--speed 0.5` slow-motion; default `1.0`.
- `watch_latest.py --speed` forwards the same option.
- `RogueLegacyEnv` passes `RL_REAL_TIME_SPEED` to the game process; C# `WaitRealTimeFrame` scales its 60 updates/s target by that factor (`60 * speed`).
- This speeds up both the visible gameplay and the auto-walk intro guide.

### Verification performed

- C# build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- With `--guide-right-rooms 0 --max-steps 30 --episodes 1 --same-seed` on `training_final.zip`:
  - `--speed 1`: episode elapsed **2.02s**, return `-0.185`
  - `--speed 2`: episode elapsed **1.02s**, return `-0.185` (identical result, 2× faster playback)

## 2026-12-19 01:10:14 EET

Branch: `rl-env`  
Commit: `13e5056` — `Add stuck penalty and horizontal progress reward`

### Summary

- Added one-time **stuck penalty** `StuckPenalty = 30.0f`: when `stuck_steps` reaches `300` and the episode truncates, `info.reward_breakdown.stuck = -30.0` fires once per episode (latched until RESET). Standing still for 300 steps is now `-3.0` step penalties plus `-30.0` stuck = **`-33.0`**.
- Added small **horizontal progress reward** `ProgressRewardPerStep = 0.005f` when a counted step moves the player horizontally by more than `ProgressPositionEpsilon = 0.25` world units (and player is alive). Jumping in place/vertical-only movement does not qualify. Net cost of an active moving step is `-0.005` (`-0.01 step + 0.005 progress`).
- New `progress` and `stuck` fields added to `info.reward_breakdown`, GUI monitor, ledger (`STUCK` event), `REWARDS.md`, and `rl/reward_test.py` scaling/sign checks.

### Verification performed

- C# build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- `rl/reward_test.py --port 5676`: all checks pass, including stuck truncation with `stuck=-30.0`; room entry `reward=4.995` (`room=5.0`, `progress=0.005`, `step_penalty=-0.01`); gold `0.1`; damage taken `-1.0`; death breakdown includes `progress=0`, `stuck=0`.

## 2026-12-19 00:41:03 EET

Branch: `rl-env`  
Commit: `230a5b9` — `Make ImGui reward window opt-in`

### Summary

Changed `--imgui` default from on to **off** for `train.py`, `evaluate.py`, and `watch_latest.py`. Pass `--imgui` explicitly to show the Dear ImGui reward window; `--no-imgui` remains accepted. Updated `howtorun.md` accordingly.

### Verification performed

- Parsed defaults: `train --imgui=False`, `evaluate --imgui=False`, `watch_latest --imgui=False` (`watch` still defaults on for one rendered game env).

## 2026-12-19 00:32:11 EET

Branch: `rl-env`  
Commit: `63fcfb2` — `Increase damage-taken loss and gold reward`

### Summary

- `DamageTakenPerHp`: `0.02` → **`0.05`** per HP lost (20 HP hit now `-1.00` instead of `-0.40`).
- `GoldPerUnit`: `0.001` → **`0.01`** per gold (10 gold now `+0.10` instead of `+0.01`).

Updated `REWARDS.md`, `rl/reward_test.py`, `reward_gui.py` weight metadata, and `optimization.md`. Main repo changes only; the side worktree was returned to clean HEAD.

### Verification performed

- C# build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- `rl/reward_test.py --port 5675` passes: `gold=0.1000`, `damage_taken=-1.0000`, room `4.990000`, all other checks pass.

## 2026-12-19 00:19:36 EET

Branch: `rl-env`  
Commit: `466d073` — `Increase step penalty to discourage jumping in place`

### Summary

Raised the per-step penalty from `-0.001` to **`-0.01`** (10×) to make idle/jumping-in-place strategies more costly. Updated `REWARDS.md`, `optimization.md`, reward breakdown reader metadata, and `rl/reward_test.py` expectations.

### Verification performed

- C# build succeeded (0 errors, existing `LocaleBuilder` warning).
- `rl/reward_test.py --port 5674` passes: counted step penalty `-0.01`, room entries `reward=4.990000` (`room=5.0`, `step_penalty=-0.01`), all other checks pass.

## 2026-12-19 00:17:19 EET

Branch: `rl-env`  
Commit: `4abf0a2` — `Add comprehensive RL optimization brainstorm in optimization.md`

### Summary

Added `optimization.md` with an exhaustive, categorized brainstorm of speed, sample-efficiency, reward-design, observation/action, C#/bridge, Python/vectorization, hardware/GPU, architectural, and crazy/impossible optimization ideas. Includes current benchmark context, likely high-ROI first steps (no-watch/no-imgui, more envs, Release build, reset/level reuse, logging suppression, profiling) and an anti-optimization list.

### Files changed

- `optimization.md` (new)

### Verification performed

- Documentation only; no runtime code changed. File written with all brainstormed ideas and committed locally.

## 2026-12-19 00:10:04 EET

Branch: `rl-env`  
Commit: `10e005d` — `Add ImGui reward monitor, best-model watch, and stronger room discovery reward`

### Summary

- Added a live **Dear ImGui reward window** (`dearpygui`) during training and rendered evaluation/watch:
  - Shows episode return, last step reward/action/step/seed, cumulative episode breakdown for every reward component, last-step breakdown, per-env returns in training, and the last 6 reward events.
  - Enabled by default when a display is available (`--no-imgui` disables it); shows the tracked/rendered env during training.
- Added **best-reward model tracking** and `--watch-after-best`:
  - Callback saves `<run-name>_best.zip` whenever rolling mean episode reward (`rollout/ep_rew_mean`) makes a new high; prints score/timesteps.
  - `--watch-after-best` launches rendered real-time evaluation of the best model after training (falling back to final if no episode completed).
  - `--watch-after-max-steps` caps post-training watch episodes.
- Increased **new room discovery** reward from `+1.0` to **`+5.0`** per unique room (`RLRewardConfig.RoomEnteredReward`); revisit penalties unchanged.
- Added `REWARDS.md` documenting every reward/loss component, value, condition, key, and tunable config field.
- Manual ledger and protocol breakdown now include all components including `room_loop` and `backtrack`; ImGui uses the same keys.

### Files changed

- `rl/reward_gui.py` (new): `RewardImGui` DearPyGui wrapper, reward event formatting, cumulative/last breakdown display, parallel-env rows, safe headless disable and context cleanup.
- `rl/evaluate.py` / `rl/watch_latest.py`: integrated ImGui monitor during rendered episodes; `--imgui`/`--no-imgui` flags, pass-through in `watch_latest.py`.
- `rl/train.py`: callback tracks best rolling reward and saves `<run-name>_best.zip`; increments ImGui training monitor (~20Hz updates); `--watch-after-best`, `--watch-after-max-steps`, `--imgui/--no-imgui`; post-training watch now runs `evaluate.py` in a subprocess (avoids DearPyGui context restart issues).
- `rl/requirements.txt`: pinned `dearpygui==2.3.1` and installed it in `rl/.venv`.
- `RogueCastle/src/RL/RLRewardConfig.cs`: `RoomEnteredReward = 5.0f`.
- `rl/reward_test.py`: updated room reward expectations to `+5.0`.
- `REWARDS.md` (new): full reward/loss reference table.
- `howtorun.md`: documented `--watch-after-best`, `--watch-after-max-steps`, ImGui window flags, and `REWARDS.md`.

### Verification performed

- C# build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- `rl/reward_test.py --port 5673`: passes with room entries `room=5.0000 reward=4.999000`; all earlier reward/death/truncation checks pass.
- DearPyGui smoke test: window created, updated, rendered 10 frames, closed without error.
- Rendered evaluation with ImGui (`--model test1_final.zip --episodes 1 --max-steps 5`): exit `0`.
- Short training with ImGui + best model (`--n-envs 2 --total-timesteps 4096 --no-watch --imgui --watch-after-best --watch-after-episodes 1 --watch-after-max-steps 20`): best checkpoint saved at 2048 (`-997.647`) and 4096 (`-502.753`), final saved, best-reward subprocess evaluated and exited `0`.

## 2026-12-18 23:59:08 EET

Branch: `rl-env`  
Commit: `bc0ccab` — `Add escalating room-loop revisit penalties`

### Summary

Added a harsher general penalty for room looping. Re-entering any already-visited room (other than the special first-castle-room backtrack) now costs `-10.0` per previous visit: first revisit `-10`, second revisit to the same room `-20`, third `-30`, etc. This accumulates per room across the episode and is tunable in `RLRewardConfig.RoomRevisitPenalty`. The existing `CastleEntrance` revisit penalty (`-100.0`) remains separate.

### Files changed

- `RogueCastle/src/RL/RLRewardConfig.cs`
  - Added `RoomRevisitPenalty = 10.0f`.
  - Added `RoomLoop` to `RLRewardBreakdown` and included it in `Total`.
- `RogueCastle/src/RL/RLEvents.cs`
  - Replaced the visited-room set with per-room visit counts (`Dictionary<string, int>`).
  - On revisiting a rewardable room: increments loop units by the number of previous visits (1, 2, 3, ...); `CastleEntrance` continues to use `CastleEntranceRevisitPenalty`.
  - Computes `breakdown.RoomLoop = -(loopUnits * RoomRevisitPenalty)` and resets it per step.
- `RogueCastle/src/RL/RLBridge.cs`
  - Added `info.reward_breakdown.room_loop`.
- `RogueCastle/src/RL/RLRewardLog.cs`
  - Manual ledger logs `ROOM LOOP` with the escalating negative reward.
- `rl/reward_test.py`
  - Added `room_loop` to expected breakdown keys, sign checks, and `-10.0` scaling checks.

### Verification performed

- Build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- Room-loop probe (`seed=0`, fixed seed, `guide_right_rooms=3`) bouncing between the starting normal room and the room to its left:
  - First return to each previously visited room: `room_loop=-10`, step reward `-10.001`.
  - Second revisit to the same room: `room_loop=-20`, step reward `-20.001`.
  - `CastleEntrance` backtrack still separately gave `backtrack=-100` / reward `-100.001`.
- `rl/reward_test.py --port 5672` still passes all checks (with `room_loop: 0` in non-looping paths).

## 2026-12-18 21:21:49 EET

Branch: `rl-env`  
Commit: `47f22bd` — `Add large backtrack penalty for returning to CastleEntrance`

### Summary

Returning to the first castle room where the last-boss door is (`CastleEntranceRoomObj`) now applies a large negative `backtrack` reward each time it is revisited. The penalty is `-CastleEntranceRevisitPenalty` (`-100.0` by default in `RLRewardConfig`); repeated entries accumulate, so door-bouncing back into that room is heavily punished instead of being a neutral/rewarding move. Literal `-inf` was intentionally avoided because it would break PPO value targets/NaN; `-100.0` is tunable in one config line.

### Files changed

- `RogueCastle/src/RL/RLRewardConfig.cs`
  - Added `CastleEntranceRevisitPenalty = 100.0f`.
  - Added `Backtrack` to `RLRewardBreakdown` and included it in `Total`.
- `RogueCastle/src/RL/RLEvents.cs`
  - Tracks per-step backtrack count; when entering `CastleEntranceRoomObj`/`"CastleEntrance"` that has already been visited (`newRoom == false`), increments the backtrack count.
  - Emits `Backtrack = -(backtracks * CastleEntranceRevisitPenalty)` in the step breakdown; reset clears it.
- `RogueCastle/src/RL/RLRewardLog.cs`
  - Manual ledger logs `BACKTRACK -100.000` for revisits to CastleEntrance.
- `RogueCastle/src/RL/RLBridge.cs`
  - Added `info.reward_breakdown.backtrack`.
- `rl/reward_test.py`
  - Added `backtrack` to expected breakdown keys and scaling checks (`-100.0` multiples, non-positive).

### Verification performed

- Build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- Backtrack probe (`seed=0`, `fixed_seed=True`, `guide_right_rooms=2`, then one `left+jump` step back into CastleEntrance):
  - returned `reward=-100.001` (`backtrack=-100`, `step_penalty=-0.001`), confirming large penalty on revisit.
- `rl/reward_test.py --port 5671` still passes all existing checks (with new `backtrack: 0` in normal path).

## 2026-12-18 21:16:24 EET

Branch: `rl-env`  
Commit: `b50fc52` — `Add real-time watch of trained model after training`

### Summary

Added two easy ways to watch a trained agent play in real time:
- `rl/watch_latest.py`: opens the newest `.zip` model in `rl/checkpoints` and plays rendered episodes at real-time speed (`RL_NO_RENDER=0`, 60 updates/s).
- `rl/train.py --watch-after`: after saving the final model, closes the training envs and launches rendered real-time evaluation of that final model automatically (`--watch-after-episodes N`, default 1).

### Files changed

- `rl/watch_latest.py` (new, executable)
  - Thin wrapper over `rl/evaluate.py` with `--model latest`; supports `--checkpoint-dir`, `--episodes`, `--seed`, `--max-steps`, `--frame-skip`, `--guide-right-rooms`, `--reward-mode`, `--device`, `--stochastic`, `--game-log`.
- `rl/train.py`
  - Added `--watch-after` and `--watch-after-episodes`; after saving `<run-name>_final.zip` on a successful run, launches `evaluate.main(...)` with real-time rendering on the saved final model.
- `howtorun.md`
  - Documented `--watch-after` and `rl/watch_latest.py`.

### Verification performed

- `rl/watch_latest.py --episodes 1 --max-steps 10`: loaded the newest checkpoint, rendered in real time (`10 steps` in `0.67s` = 4×60Hz), clean close.
- `rl/train.py` smoke with `--watch-after --watch-after-episodes 1` (small 8-step run to `/tmp/rl_watch_after_test`): trained, saved final model, then automatically launched and completed 1 rendered real-time episode, exit `0`.

## 2026-12-18 21:03:10 EET

Branch: `rl-env`  
Commit: `a4edbe6` — `Fix RL curriculum exploits, pause bug, and add down-jump action`

### Summary

Phase 9 curriculum fixes after watching early training: removed infinite room-entry farming, excluded the starting hub/level-up area and training dummy from rewards, added down+jump action 12 for dropping through ledges, fixed background game windows getting auto-paused when unfocused, defaulted training to a fixed seed with a guided straight-right start through the two intro rooms, made training runs much shorter for fast iteration, and deleted the old poisoned training outputs before starting fresh.

### Files changed

- `RogueCastle/src/RL/RLEvents.cs`
  - Room reward now only counts the first visit to each unique room per episode (`HashSet` keyed by name/X/Y); revisits and door ping-pong give no room reward.
  - Starting hub / castle level-up rooms (`StartingRoomObj`, `Name == "Start"`, or `LevelType.NONE`) are non-rewardable; damage dealt/taken, gold, and room rewards are suppressed there.
  - `ResetEpisode()` clears visited rooms and rewardable-room state.
- `RogueCastle/src/Game Objects/EnemyObjs/EnemyObj.cs`
  - Explicitly skips `EnemyType.Dummy` for damage-dealt rewards (both melee and player projectiles).
- `RogueCastle/src/RL/RLBridge.cs`
  - Added action `12` = `ButtonDown | ButtonJump` (drop through ledges).
  - Set `LevelEV.ENABLE_OFFSCREEN_CONTROL = true` in AI mode.
- `RogueCastle/src/Screens/Base Objects/RCScreenManager.cs`
  - `PauseGame` is a no-op in AI mode, so losing window focus no longer opens the pause screen/pauses background training envs.
- `rl/rogue_env.py`
  - Action space changed from `Discrete(12)` to `Discrete(13)`.
  - Added `fixed_seed=True` mode: every reset uses the constructor seed.
  - Added `guide_right_rooms`: after reset, automatically waits for intro unlock and walks right through that many intro rooms (alternating right+jump and right) before returning the first observation; guide transitions are detected from room reward events or room-edge X wrap.
- `rl/reward_wrapper.py` (new)
  - `RewardModeWrapper`: `full` or `combat` (masks only the room-entry component; weights unchanged).
- `rl/record_episodes.py` (new)
  - Records policy/random episodes to JSONL with actions, rewards, breakdown, player/enemy/projectile/door obs slices, and info; supports `--reward-mode`, `--guide-right-rooms`, and `--same-seed`.
- `rl/train.py`
  - Defaults shortened for fast iteration: `--total-timesteps 20000`, `--checkpoint-freq 10000`, `--n-steps 512`, `--batch-size 256`, `--n-epochs 5`.
  - Default fixed seed for all envs/episodes (`--vary-seeds` opts out), `--guide-right-rooms 2` default.
  - Default watch mode renders one env (`--watch` on, `--no-watch` for fastest, `--watch-rank`, `--watch-realtime`).
  - Handles training exceptions/interrupts with cleanup and still saves final model.
- `rl/evaluate.py`, `rl/random_agent.py`, `rl/record_episodes.py`
  - Added `--guide-right-rooms` default `2`; evaluator/recorder support `--same-seed`.
- `rl/reset_test.py`
  - Random action sampling covers 13 actions.

### Verification performed

- Build succeeded with 0 errors (1 pre-existing `LocaleBuilder` warning).
- `check_env` passes with `Box(-1, 1, (133,), float32)` and `Discrete(13)`.
- Guided reset (seed `0`, fixed): `guide_steps=190`, `guide_rooms=2`, starts in the first normal room with Zombie (`enemy0=[0.488, -0.002, 1.0, 0.588]`), repeated resets deterministic.
- Parallel reset test with 4 simultaneous envs (only one focused) after `PauseGame` fix: all 4 reached `guide_steps=190`, `guide_rooms=2` (previously 3/4 stuck/truncated).
- Dummy/hub reward probe: attacking the training dummy in the starting hub gives `damage_dealt=0` across all hits.
- Unique-room reward check (before deleting old data): stochastic replay of the old door-bouncing exploit for 1000 steps went from ~666 room reward events (`room=666` in 2000 steps) to `room=2.0` total (two unique rooms only).
- Deleted old poisoned runs/checkpoints (`rl/runs`, `rl/checkpoints`) and ran fresh default 20k training:
  - `[train] ... total_timesteps=20000 checkpoint_freq=10000 seed=0 seed_mode=fixed guide_right_rooms=2 watch=0`
  - completed in `36.75s` at ~`614 steps/s`; checkpoints at 10k/20k and final model saved.
  - reward curve logged: `ep_len_mean ~1.14e3`, `ep_rew_mean ~-11.8` at 20k (still early; deterministic recording at 20k still chooses action 12 in place and truncates at 308 steps, so more training/tuning is still needed).
- Phase 7 regression `rl/reward_test.py --port 5670` still passes all checks.

## 2026-12-18 20:16:46 EET

Branch: `rl-env`  
Commit: `357dddf` — `Add Phase 8 Python Gymnasium package and training scripts`

### Summary

Implemented Phase 8: added the Python Gymnasium environment wrapping the TCP bridge and the training/evaluation tooling. `rl/.venv` was created with Python 3.13.18 and includes `gymnasium`, `numpy`, `stable-baselines3`, `torch`, and `tensorboard` from `rl/requirements.txt` (venv and training outputs are gitignored). Added optional wall-clock pacing (`RL_REAL_TIME=1`) in the C# bridge so rendered evaluation plays at real-time 60 updates/s. Phase 9 has not been started.

### Files changed

- `rl/requirements.txt` (new)
  - Pins: `gymnasium==1.4.0`, `numpy==2.5.5`, `stable-baselines3==2.9.2`, `torch==2.16.0`, `tensorboard==2.22.0`.
- `rl/rogue_env.py` (new, executable)
  - `RogueLegacyEnv(gymnasium.Env)` launches one game subprocess per env, selects a free TCP port, passes `RL_AI=1`, `RL_PORT`, `RL_FRAME_SKIP`, `RL_NO_RENDER`, and `RL_REAL_TIME`, retries the socket connection, and supports optional `xvfb-run -a` wrapping on headless machines.
  - Reads observation length from the first `RESET` response and creates `Box(-1, 1, shape=(obs_len,), float32)`; action space is `Discrete(12)`.
  - `reset(seed)`, `step(action)`, `render()`, `close()` implement the Gymnasium API; `render_mode="human"` enables rendering (`RL_NO_RENDER=0`) and real-time pacing.
  - On exceptions/reset/step failures and in `close()`, sends `CLOSE`, waits briefly, then signals the process group with SIGTERM/SIGKILL as needed; `__del__` is a best-effort cleanup.
  - `seed=None` episodes sample deterministic level seeds from Gymnasium RNG seeded by constructor seed; explicit `reset(seed=...)` uses that level seed.
- `rl/random_agent.py` (new, executable)
  - Runs random actions for N episodes and prints per-episode return, steps, termination flags, speed, and summary mean return / steps per second.
- `rl/train.py` (new, executable)
  - PPO (`MlpPolicy`) over `SubprocVecEnv` with N parallel game instances (default 4), `VecMonitor`, TensorBoard logging (`rl/runs`), and custom `TimestepCheckpointCallback` saving every `--checkpoint-freq` total environment steps (default 100k, named `<run-name>_<timesteps>_steps.zip`).
  - Supports `--resume <zip>` and `--resume latest`; saves `<run-name>_final.zip` on normal finish or Ctrl+C; closes VecEnv in `finally`.
- `rl/evaluate.py` (new, executable)
  - Loads a PPO checkpoint (path or `latest`), runs rendered episodes with real-time rendering ON (`render_mode="human"`), reports per-episode return/steps/termination and mean return.
- `RogueCastle/src/RL/RLBridge.cs`
  - Reads `RL_REAL_TIME`; when enabled, pauses each fixed update to a 60 Hz wall-clock schedule using `Stopwatch`/sleep+spin; reset resynchronizes the pacing clock. Default path and log format unchanged when disabled.
- `.gitignore`
  - Ignores `.venv/`, `rl/.venv/`, `rl/runs/`, `rl/checkpoints/`, `rewards.log`, `__pycache__/`, and `*.py[cod]`.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`LocaleBuilder.SPACE_SEPARATOR CS0414`).

Environment check (`stable-baselines3.common.env_checker.check_env`):

```bash
rl/.venv/bin/python - <<'PY'
import sys
sys.path.insert(0, "rl")
from rogue_env import RogueLegacyEnv
from stable_baselines3.common.env_checker import check_env
env = RogueLegacyEnv(seed=0, log_path="/tmp/rl_p8_envcheck_game.log")
print(env.observation_space, env.action_space)
check_env(env, warn=True)
obs, info = env.reset(seed=123)
obs, reward, terminated, truncated, info = env.step(0)
env.close()
PY
```

Result: `Box(-1.0, 1.0, (133,), float32)` and `Discrete(12)`; `check_env OK`; reset/step observations shape `(133,)`; clean close.

Random agent (10 episodes):

```bash
rl/.venv/bin/python rl/random_agent.py --episodes 10 --seed 0 --max-steps 5000 --log-dir /tmp/rl_p8_random_logs
```

Result: all 10 episodes ran and closed cleanly; summary `episodes=10 total_steps=10747 mean_return=-0.975 steps/s=1116.5` (random play hits stuck/max-step truncation, as expected).

Training smoke tests:

```bash
rl/.venv/bin/python rl/train.py --n-envs 2 --total-timesteps 128 --checkpoint-freq 64 \
  --n-steps 32 --batch-size 32 --n-epochs 2 --log-dir /tmp/rl_p8_train/runs \
  --checkpoint-dir /tmp/rl_p8_train/ckpt --run-name smoke --game-log-dir /tmp/rl_p8_train/game
```

Result: checkpoints saved at 64 and 128 steps (`smoke_64_steps.zip`, `smoke_128_steps.zip`), TensorBoard event file written in `/tmp/rl_p8_train/runs/smoke_1`, final model saved; no leftover game processes.

```bash
rl/.venv/bin/python rl/train.py --n-envs 2 --total-timesteps 64 --checkpoint-freq 64 \
  --n-steps 32 --batch-size 32 --n-epochs 2 --log-dir /tmp/rl_p8_train/runs \
  --checkpoint-dir /tmp/rl_p8_train/ckpt --run-name resume_test \
  --resume /tmp/rl_p8_train/ckpt/smoke_64_steps.zip
```

Result: resumed at timestep 64, saved `resume_test_128_steps.zip`, clean exit.

N=4 parallel smoke (`--n-envs 4 --total-timesteps 64 --n-steps 8 --batch-size 16`): completed `total_timesteps=64`, checkpoint saved, final model saved, no leftover `RogueLegacy.exe` processes.

Evaluation smoke:

```bash
rl/.venv/bin/python rl/evaluate.py --model /tmp/rl_p8_train/ckpt/smoke_final.zip \
  --episodes 1 --max-steps 20 --game-log /tmp/rl_p8_eval_game.log
```

Result: `episode 1/1: return=-0.020 steps=20 reason=step-cap elapsed=1.35s` (20 steps × 4 updates / 60 Hz = 1.33 s, real-time pacing); game log showed `[RL] AI mode: frame_skip=4, no_render=0, fixed_dt=1/60s, audio=disabled, real_time=1.` and clean close.

Regression: `rl/reward_test.py --port 5667` still passed all Phase 7 checks after the C# pacing change.

## 2026-12-18 20:00:31 EET

Branch: `rl-env`  
Commit: `fab2338` — `Remove GitHub Actions CI workflow`

### Summary

Removed the GitHub Actions workflow so pushes and pull requests no longer trigger the upstream Linux / NativeAOT CI jobs for this fork. No game or RL runtime code changed.

### Files changed

- `.github/workflows/ci.yml` (deleted)
  - Removed the `CI` workflow (`on: [push, pull_request]`) and its Linux debug/release build and Steam Linux Runtime NativeAOT jobs.

### Verification performed

- `git rm .github/workflows/ci.yml` removed the only workflow file.
- Committed locally and pushed `fab2338` to `origin/rl-env`.
- Future pushes no longer have a workflow to run; any workflows already queued from earlier pushes can be canceled in the repository's Actions tab.

## 2026-12-18 19:57:00 EET

Branch: `rl-env`  
Commit: `f19f82d` — `Add optional live reward ledger for manual play`

### Summary

Side quest: added an opt-in live reward ledger file for manual play. Set `RL_REWARD_LOG=<path>` (or `RL_REWARD_LOG=1` for `rewards.log`) when launching the game normally (`RL_AI` not required) and reward events are appended as readable lines with delta, running run total, and details. Without the env var, behavior is unchanged.

### Files changed

- `RogueCastle/src/RL/RLRewardLog.cs` (new)
  - Opens the ledger in append mode with `FileShare.ReadWrite` and `AutoFlush`, so `tail -f <path>` works while playing.
  - Writes session header/footer, run-start separators, and aligned event lines for damage dealt, damage taken, gold collected, room entered, and death using `RLRewardConfig` weights.
  - Logs the current run total (reset at each run start); handles missing directories and `~/...` paths; I/O failures disable logging without crashing the game.
- `RogueCastle/src/RL/RLEvents.cs`
  - Event hooks now feed `RLRewardLog` when enabled, even with `RL_AI` unset; AI reward accumulation remains gated to AI mode.
  - Manual mode tracks first-room baseline and resets run state for a new run after death.
- `RogueCastle/src/Game.cs`
  - Initializes `RLRewardLog` at startup and closes/flushed the ledger in `OnExiting`.

### Verification performed

- Build succeeded with 0 errors (pre-existing `LocaleBuilder` warning).
- Normal mode with `RL_REWARD_LOG=/tmp/rl_side_manual.log` (no `RL_AI`):
  - Game log: `[RL] Reward ledger: /tmp/rl_side_manual.log`.
  - Ledger recorded session header, `--- run started ... at Start [NONE] @ 0,0 ---` as the baseline (no room reward), and clean close footer.
- AI mode with `RL_REWARD_LOG=/tmp/rl_side_ai.log` plus `rl/reward_test.py --port 5665`: all reward checks passed, and the ledger recorded lines such as:
  - `ROOM ENTERED +1.000 total: +1.000 CastleEntrance [CASTLE] @ 2640,0`
  - `DAMAGE DEALT +0.250 total: +2.270 25 HP dealt`
  - `GOLD COLLECTED +0.010 total: +1.860 10 gold`
  - `DAMAGE TAKEN -0.400 total: +1.600 20 HP taken`
  - `DEATH -10.000 total: -9.630 run ended`
- `rl/reward_test.py` without `RL_REWARD_LOG`: all checks still passed, no ledger output.

## 2026-12-18 19:51:48 EET

Branch: `rl-env`  
Commit: `c2b3ef2` — `Add Phase 7 rewards and termination tracking`

### Summary

Implemented Phase 7: the bridge now computes a weighted reward per agent step and returns the total plus `info.reward_breakdown`, with `done` on player death and `truncated` on max steps or stuck play. All reward weights and termination limits live in `RLRewardConfig`. Reward events are hooked directly at gameplay methods (no polling), reset clears episode state, and normal mode without `RL_AI=1` is unchanged.

Also fixed an AI-mode no-render behavior gap found while testing gold pickup: skipping `Draw` had stopped animation advancement and item-drop collection counters, which logic-dependent objects (`ItemDropObj`, traps, chests, etc.) read through `CurrentFrame`/`IsAnimating`. AI mode now advances animations only for the active room, player, projectiles, item drops, and impact effects; normal rendering still advances animations in `Draw` as before.

### Files changed

- `RogueCastle/src/RL/RLRewardConfig.cs` (new)
  - Central tunables: `DamageDealtPerHp=0.01`, `DamageTakenPerHp=0.02`, `GoldPerUnit=0.001`, `RoomEnteredReward=1.0`, `DeathPenalty=10.0`, `StepPenalty=0.001`, `MaxEpisodeSteps=5000`, `StuckStepLimit=300`, `StuckPositionEpsilon=1.0`.
  - `RLRewardBreakdown` struct exposes components and `Total`.
- `RogueCastle/src/RL/RLEvents.cs` (new)
  - Accumulates per-step damage dealt/taken, gold, room changes, death, and event count; records last player position to count stuck steps (no movement > epsilon and no events); latches death once per episode and truncation until reset; `ConsumeStep` applies weights and resets per-step accumulators.
- `RogueCastle/src/RL/RLBridge.cs`
  - Enables AI manual animation updates; marks STEP observations as counted and RESET observations as uncounted; emits top-level `reward`, `done`, `truncated` and `info.episode_step`, `info.stuck_steps`, `info.reward_breakdown` (`damage_dealt`, `damage_taken`, `gold`, `room`, `death`, `step_penalty`).
- `RogueCastle/src/RL/RLReset.cs`
  - Calls `RLEvents.ResetEpisode()` at the start of a fresh run.
- `RogueCastle/src/Game Objects/Player/PlayerObj.cs`
  - Records actual `CurrentHealth` loss as damage taken in `HitPlayer`; records death in `Kill`.
- `RogueCastle/src/Game Objects/EnemyObjs/EnemyObj.cs`
  - Records actual health loss in `HitEnemy` for player hits and in `CollisionResponse` for player-owned projectile hits.
- `RogueCastle/src/Game Objects/ItemDropObj.cs`
  - Records gold collected with the final gold amount after bonuses; in AI manual-animation mode the collection counter advances from Update instead of Draw.
- `RogueCastle/src/Screens/ProceduralLevelScreen.cs`
  - Records room transitions after `CurrentRoom` is updated; advances item-drop collection counters after physics update; advances active animations at end of Update in AI mode.
- `DS2DEngine/src/GameObjs/GameObj.cs`, `SpriteObj.cs`, `ObjContainer.cs`
  - Added RL-only `RLAdvanceAnimation` mirroring the animation block in `Draw` (containers recurse into drawn children); Draw's own animation block is gated off when manual animation updates are enabled; monotonic `RLAnimationFrame` guards one advance per frame under fixed timestep.
- `RogueCastle/src/Game Objects/RoomObjs/RoomObj.cs`
  - Added RL room animation traversal over `GameObjList`, `BorderList`, `EnemyList`, `TempEnemyList`, and `DoorList`.
- `RogueCastle/src/Managers/ItemDropManager.cs`, `ProjectileManager.cs`, `ImpactEffectPool.cs`
  - Added RL animation/counter advancement for active item drops, projectiles, and impact effects (including finished-effect cleanup without Draw).
- `rl/reward_test.py` (new, executable)
  - Tests reset zeroing, per-step penalty and total/breakdown equality on every response, +/- scaling of all reward components, stuck truncation and latching, room entries, gold, damage dealt/taken, death one-shot penalty, max-step truncation at 5000, and reset clearing.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors (1 pre-existing `LocaleBuilder.SPACE_SEPARATOR` `CS0414` warning on full compile).

Phase 7 reward/termination test:

```bash
RL_AI=1 RL_PORT=5658 RL_NO_RENDER=1 RL_FRAME_SKIP=4 \
  mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/reward_test.py --port 5658
```

Result (exit `0`):

- `stuck: OK truncated at episode_step=378 (stuck_steps=300, latched, cleared by RESET)`
- Room entries: `step=93 room=1.0000 reward=0.999000`, `step=190 room=1.0000 reward=0.999000` (includes `-0.001` step penalty)
- `damage_dealt: step=221 reward=0.2500` (25 HP * `0.01`)
- `gold: step=229 reward=0.0100` (10 gold * `0.001`)
- `damage_taken: step=234 reward=-0.4000` (-20 HP * `0.02`)
- `death: step=662 episode_step=679 breakdown={damage_dealt: 0, damage_taken: -0.399999976, gold: 0, room: 0, death: -10, step_penalty: -0.001}`
- Death latch: `done=true` persisted, death reward was not repeated on following steps, and `RESET 12345` cleared death state.
- `max-step: OK truncated at episode_step=5000 (latched, cleared by RESET)` while `stuck_steps < 300`.
- `all reward/termination checks passed (obs_len=133)`; clean server close.

Regression and stress checks (final code):

- `rl/obs_test.py --drive-steps 80`: observation test OK, clean close.
- `rl/input_test.py`: warmup ready after 17 steps; right `delta=0.4798`, jump `delta=-1.0305`, attack started over 60 steps; clean close.
- `rl/death_test.py`: died deterministically at step 662 with `done=true`, persistence OK, reset-after-death OK, clean close.
- `rl/reset_test.py --resets 200 --steps 30 --pid <game_pid>`: determinism OK (31 samples identical, `obs_len=133`); `stress OK: 200 resets, 6000 random steps, obs_len=133, done_steps=0, elapsed=42.82s, avg_reset=0.1719s max_reset=0.2062s`; RSS baseline at reset 20 `351516 KB` to `354636 KB` at reset 200 (`+3120 KB`).
- `rl/smoke_test.py --steps 400 --frame-skip 4 --warmup-ready`: `400 steps in 0.612s = 653.26 steps/s (frame_skip=4, 2613.06 updates/s)`.
- Normal mode without `RL_AI`: `timeout 8 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle` remained running until timeout (exit `124`), loaded level layout hash `D72DF534`, printed no bridge/AI-mode lines.

### Notes

- `STEP` observations are counted steps and include `-0.001`; `RESET` responses report zero reward/breakdown with `episode_step=0`, `stuck_steps=0`, and `truncated=false`.
- `info.step` remains the bridge lifetime step counter; `info.episode_step` resets each episode.
- First room entry after reset is baselined for room reward (no +1.0); subsequent room transitions award `+1.0`.
- Stuck truncation uses unchanged position (>1.0 world unit considered movement) and no reward/room/death events; movement or any event resets stuck progress.
- Killing the enemy also verified gold pickup with collection delay advancing in no-render mode (`gold=0.01` for a 10-gold coin drop).

## 2026-12-18 19:14:22 EET

Branch: `rl-env`  
Commit: `0251442` — `Add Phase 6 normalized observation vector and tests`

### Summary

Implemented Phase 6: the bridge `obs` field is now a fixed-length, normalized observation vector instead of the old raw `[x, y, health]`. The spec is documented in `RL_OBS_SPEC.md` with exact indices and normalization; Python consumers read the observation length from the first `RESET` response so the vector size can change without duplicating it in the env. Phase 7 has not been started.

### Files changed

- `RL_OBS_SPEC.md` (new)
  - Documents version, fixed length `133`, all indices, normalization scales, clipping, padding/sentinels, filtering/sorting, terrain grid geometry, and the requirement that Python reads `len(reset_msg["obs"])` to construct its observation space.
- `RogueCastle/src/RL/RLObservation.cs` (new)
  - Fills the fixed vector in order:
    - Player (12): room-relative normalized x/y, vx/vy (scale `1000`), hp/mp fractions, on-ground, facing (`-1/+1`), attack/spell/dash/block ready flags.
    - Nearest 5 enemies (20): relative dx/dy (scale `1320`), hp fraction, `Type / EnemyType.Total`; live enemies from `EnemyList` + `TempEnemyList`, sorted by squared distance, zero-padded.
    - Nearest 5 hostile projectiles (20): relative dx/dy (`1320`), vx/vy (`1200`), filtered to live/visible projectiles with damaging collision tags, sorted by distance, zero-padded; velocity uses acceleration, falling back to heading × speed.
    - Terrain grid (77): 11×7 tiles of 60×60 px anchored on the player's floor-divided tile; row-major top-to-bottom/left-to-right; `1` if a collidable `TerrainObj.Bounds` intersects the cell, else `0`.
    - Doors (4): normalized distances for `[left, right, top, bottom]`, `-1` sentinel if no door on that side; special `DoorPosition="None"` doors are assigned by room geometry.
  - Uses static scratch slots cleared after each fill to avoid allocations and stale references.
- `RogueCastle/src/Game Objects/Player/PlayerObj.cs`
  - Added read-only `IsAttackReady`, `IsSpellReady`, `IsDashReady`, `IsBlockReady` flags matching the gameplay input conditions.
  - Made `ResetForRLRun()` also clear `m_isTouchingGround`, `m_blinkTimer`, and `m_closestGround` so repeated same-seed resets start from an identical player state (fixed a determinism difference caught by the observation tests).
- `RogueCastle/src/RL/RLBridge.cs`
  - Replaced raw `obs` values with `RLObservation.Fill(...)` output (133 invariant-culture floats). Kept `reward`, `done`, `truncated`, and `info` diagnostics unchanged.
- `rl/obs_test.py` (new, executable)
  - Reads observation length from first `RESET`, validates finite values in `[-1, 1]` and binary terrain grid on every response, prints player/enemy/projectile/terrain/doors slices, and drives actions to verify length consistency.
- `rl/input_test.py`, `rl/reset_test.py`, `rl/death_test.py`
  - Updated to the new normalized observation layout (`hp_fraction` at index `4`, normalized x/y for movement/jump checks) and to verify consistent observation length.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

Observation test:

```bash
RL_AI=1 RL_PORT=5606 RL_NO_RENDER=1 RL_FRAME_SKIP=4 \
  mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/obs_test.py --port 5606 --drive-steps 80
```

Result: `obs_len=133` read from first `RESET`; player slice `[-0.9937, 0.7222, 0.5, 0, 1, 1, 0, 1, 1, 1, 0, 0]`; nearest enemy `[0.327, 0.0303, 1, 0.8824]` (training dummy, type 30/34); projectile slot zeros; doors `[-1, 1, -1, -1]`; terrain grid 10/77 solid cells; drove 80 mixed actions with all responses validated; clean exit status 0.

Determinism / regression checks:

- 8 consecutive `RESET 12345` + identical 30-action sequences produced byte-identical observation sequences every time.
- `rl/reset_test.py --resets 20 --steps 20`: `obs_len=133`, determinism OK (31 samples identical), 400 random steps, avg reset `0.1757s`, max `0.2064s`, clean exit status 0.
- `rl/death_test.py`: still died deterministically at step 648 (`hp_fraction=0`, `done=true`), `done` persisted, `RESET` revived to `hp_fraction=1`, clean exit status 0.
- `rl/input_test.py`: right/jump/attack still pass using normalized x/y (jump threshold adjusted), clean exit status 0.
- No-render smoke performance: `200 steps in 0.307s = 651.47 steps/s (frame_skip=4, 2605.87 updates/s)` (~4% observation overhead versus Phase 4's ~678 steps/s, still well above 60 fps).
- Normal mode without `RL_AI`: timeout exit `124`, no bridge/AI output.

### Notes

- This replaces the Phase 2 raw `obs` layout; any scripts reading raw `obs[0..2]` must use the new spec indices (`obs[0]=player_x`, `obs[1]=player_y`, `obs[4]=hp_fraction`).
- For a fresh Knight, `dash_ready` and `block_ready` are `0` because the Knight has no dash charges and `CanBlock` requires Knight2; this reflects current gameplay capability.
- Terrain solid checks use `TerrainObj.Bounds`, which is conservative for rotated terrain.
- Pushable/breakable objects not in `TerrainObjList` are not included in the solid grid; door slots are reported separately.

## 2026-12-18 19:02:25 EET

Branch: `rl-env`  
Commit: `a8bbf99` — `Add Phase 5 synchronous RESET, death handling, and stress tests`

### Summary

Implemented Phase 5: `RESET <seed>` now synchronously disposes the previous run, resets fixed Knight/Dagger starting stats and player state, seeds `CDGMath`, and builds a fresh deterministic castle in-place without title/lineage/loading screens. Player death in AI mode reports `done=true` and waits for the next `RESET` without showing game-over/lineage screens. Phase 6 has not been started.

### Files changed

- `RogueCastle/src/RL/RLReset.cs` (new)
  - `GetInitialSeed()` uses the CLI seed if present, else valid `RL_SEED`, else `0`.
  - `StartFreshRun(int seed)` stops tweens, clears physics objects, ensures screen-manager content/player, removes old screens, reclaims old-run objects, recreates fixed Knight/Dagger `PlayerStats` (health/mana 100, no traits/gear, tutorial complete), resets the persistent `PlayerObj`, re-seeds `CDGMath` before `PlayerStats` and again immediately before `LevelBuilder2.CreateLevel(null, Game.Area1List)`, resets the fixed AI clock, logs the layout hash, attaches the player/map, adds the new `ProceduralLevelScreen`, and flushes FNA3D deferred disposals in no-render mode via `SetRenderTarget(null); Present()`.
- `RogueCastle/src/RL/RLStartup.cs`
  - Added `ApplyRunSeed(int seed)` for runtime resets.
  - `StartCastleRun()` delegates to `RLReset.StartFreshRun(...)` when `RL_AI=1`; normal non-AI path unchanged.
- `RogueCastle/src/RL/RLBridge.cs`
  - `Configure` forces direct-castle flags (`LOAD_SPLASH_SCREEN=false`, `LOAD_TITLE_SCREEN=false`, `RUN_TESTROOM=false`, `RUN_TUTORIAL=false`, `DISABLE_SAVING=true`) in AI mode so RESET/startup never touch save files or menu screens.
  - `RESET <seed>` now executes `RLReset.StartFreshRun(seed)` and returns a fresh-run observation after one update.
  - Observation `done` is `true` while the player is killed (`player.IsKilled`), otherwise `false`.
- `RogueCastle/src/Game.cs`
  - Added `RLResetClock()` to reset the fixed timestep accumulator/TotalGameTime for deterministic episodes.
  - AI mode builds the first fresh run synchronously before consuming the first bridge command (works with or without `--start-castle`).
- `RogueCastle/src/Game Objects/Player/PlayerObj.cs`
  - Added `ResetForRLRun()`: stops any active external logic set, calls `Reset()`, clears timers/effects/dash/attack/flight/spell state, unlocks controls, and restores full health/mana.
- `RogueCastle/src/Screens/Base Objects/RCScreenManager.cs`
  - Added `RLPrepareForReset()` (loads screen-manager content/player if needed) and `RLResetScreens()` (removes overlays top-down so their `OnExit` can still access the old level, disposes the level last, and reinitializes cached screens if a cached overlay was active).
- `RogueCastle/src/Screens/ProceduralLevelScreen.cs`
  - `RunGameOver()` returns immediately in AI mode so death does not open `GameOverScreen`.
- `rl/reset_test.py` (new, executable)
  - Verifies same-seed determinism across two resets with a fixed 30-step action sequence, then loops resets with random actions, validates responses, and optionally logs game RSS (`--pid`, `--rss-warmup`).
- `rl/death_test.py` (new, executable)
  - Drives a deterministic random-action traversal until death, verifies `done=true` persists, health is 0, and `RESET` revives into a fresh live run.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

200-reset stress run (current implementation):

```bash
RL_AI=1 RL_PORT=5600 RL_NO_RENDER=1 RL_FRAME_SKIP=4 \
  mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/reset_test.py --port 5600 --resets 200 --steps 60 --pid <game_pid>
```

Result:

- Same-seed determinism: 31 reset+action samples identical (`seed=12345`, final obs `[383.333923, 620.99115, 100]`).
- 200 resets + 12,000 random steps completed in `51.34s`; average reset `0.1757s`, max `0.2353s`; exit status 0; no crashes or exceptions.
- RSS after warmup: `349248 KB` at reset 20 → `351400 KB` at reset 200 (`+2152 KB` over 180 resets, ~12 KB/reset; stable plateau after initial Mono/allocator warmup).
- Same seed produced the same layout hash every time (`12345` → `115 rooms, hash D72DF534`; `54321` → `119 rooms, hash A4AAE404`; several other seeds also deterministic).

Overlay-reset check:

- Walked left out of the starting room to open `SkillScreen`, then sent `RESET 12345` twice while the overlay was active. Both resets returned `[8.333349, 620, 100]` with `locked=true`; logs showed clean `Disposing Skill Screen` / `Disposing SkillUnlock Screen` and reinitialized cached screens; exit status 0.

Death handling check:

```bash
python3 rl/death_test.py --port 5596 --max-steps 1200
```

Result: player died deterministically at step 648 (`obs=[6402.48633, 480.994354, 0]`, `done=true`), `done=true` persisted for subsequent steps, no game-over screen appeared, and `RESET 12345` returned `[8.333349, 620, 100]` with `done=false`; exit status 0.

Regression checks:

- No-render smoke performance after restoring `SuppressDraw` + manual FNA3D flush: `200 steps in 0.295s = 677.52 steps/s (frame_skip=4, 2710.09 updates/s)`.
- `rl/input_test.py` still passed right movement, jump (min y delta `-369.99`), attack (`logic=True, attack=True`), and clean `CLOSE`; exit status 0.
- AI mode without `--start-castle` using `RL_SEED=12345`: created `115 rooms, hash D72DF534`; `RESET 54321` created `119 rooms, hash A4AAE404`; clean exit status 0.
- Normal mode without `RL_AI`: stayed alive until timeout (exit 124), no bridge/AI log lines.

### Notes

- `ProceduralLevelScreen` creates several GPU render targets/border textures per run. In `RL_NO_RENDER=1` mode `SuppressDraw` skips FNA present, which otherwise defers FNA3D resource disposal and looks like a memory leak; `RLReset.StartFreshRun` now forces a present after rebuilding so memory stays flat.
- Some seeds (e.g. `14345`) trigger the existing `LevelBuilder2` retry warnings (`Ran out of available rooms to make`, `Could not find suitable boss room`) and still deterministically produce a valid smaller layout (`112 rooms, hash 49FAAAE2`). These are pre-existing generation messages, not crashes.
- The starting-room interior intro still locks controls for ~1 second (about 15 noop steps at `RL_FRAME_SKIP=4`) and auto-walks right before agent actions take effect. Please ask if you want later phases to skip this intro on reset.

## 2026-12-18 18:34:27 EET

Branch: `rl-env`  
Commit: `32ae754` — `Add Phase 4 lockstep timing, frame skip, and no-render mode`

### Summary

Implemented Phase 4: AI mode now runs with deterministic fixed 1/60 s game updates, one Python `STEP` executes `RL_FRAME_SKIP` updates (default 4) with the same action, vertical sync is disabled in AI mode, `RL_NO_RENDER=1` skips rendering while keeping the graphics device alive, and audio initialization is skipped in AI mode. Normal mode behavior is unchanged. Phase 5 has not been started.

### Files changed

- `RogueCastle/src/RL/RLBridge.cs`
  - Added `Configure(Game)` called early from the `Game` constructor to read AI environment settings before content loads: `RL_AI`, `RL_FRAME_SKIP` (default `4`; invalid values log a warning and fall back to `4`), and `RL_NO_RENDER`.
  - In AI mode sets `IsFixedTimeStep = false` and `graphics.SynchronizeWithVerticalRetrace = false`, and logs `[RL] AI mode: frame_skip=..., no_render=..., fixed_dt=1/60s, audio=disabled.`.
  - Added `FixedTimestepTicks = 166667` (1/60 s), `FrameSkip`, and `NoRender` properties.
  - Reworked lockstep frame handling with `m_framesRemaining`: a `STEP` runs for `RL_FRAME_SKIP` game updates before sending one observation and blocking for the next command. `JustPressed` edge state is active only on the first update of a step; held state remains active for all updates in the step. `RESET`/malformed commands still process as one update.
  - Added `RL_FRAME_SKIP` parsing/logging and kept `CLOSE`/disconnect exit behavior.
- `RogueCastle/src/Game.cs`
  - Calls `RLBridge.Configure(this)` in the constructor.
  - Skips `SoundManager` initialization/wave/sound bank loading in AI mode; existing null-audio guards make all sound calls safe no-ops.
  - In AI mode `Update` builds a deterministic fixed `GameTime`: elapsed time is always `166667` ticks (1/60 s), `TotalGameTime` accumulates from that fixed clock, and the same fixed `GameTime` is passed through `Tween`, `ScreenManager`, `SoundManager`, `InputManager`, and `base.Update`. Normal mode keeps the original real-time/frame-limit logic.
  - Calls `SuppressDraw()` after `EndFrame` when `RL_NO_RENDER=1`, and `Draw` returns early in no-render AI mode without touching the graphics device lifecycle.
- `rl/smoke_test.py`
  - Added timing output: `timing: N steps in Ts = X steps/s (frame_skip=..., Y updates/s)`.
  - Added `--frame-skip` (default from `RL_FRAME_SKIP` or `4`), `--warmup-ready` (untimed `STEP 0` until loading/intro complete and player unlocked), and `--warmup-timeout`.
- `rl/input_test.py`
  - Made warmup time-based (`--warmup-timeout`, default 30 s) so it still reaches the controllable state when AI mode runs unthrottled.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

No-render performance run:

```bash
RL_AI=1 RL_PORT=5567 RL_NO_RENDER=1 RL_FRAME_SKIP=4 \
  timeout 60 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/smoke_test.py --port 5567 --steps 200 --frame-skip 4 --warmup-ready
```

Result: warmup ready after 3473 noop steps; `200 steps in 0.293s = 683.72 steps/s (frame_skip=4, 2734.87 updates/s)`; `CLOSE` closed cleanly; game exited status 0. Log showed `[RL] AI mode: frame_skip=4, no_render=1, fixed_dt=1/60s, audio=disabled.` and the same layout (`115 rooms, hash D72DF534`).

Rendered performance run (`RL_NO_RENDER=0`, vsync still disabled):

```bash
RL_AI=1 RL_PORT=5573 RL_NO_RENDER=0 RL_FRAME_SKIP=4 \
  timeout 90 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/smoke_test.py --port 5573 --steps 200 --frame-skip 4 --warmup-ready --warmup-timeout 45
```

Result: `200 steps in 1.050s = 190.52 steps/s (frame_skip=4, 762.10 updates/s)`; clean exit status 0.

Fixed timestep / frame-skip determinism check:

- `RL_FRAME_SKIP=1`: after warmup, four `STEP 2` observations moved x through `250.000412`, `258.333771`, `266.6671`, `275.000458` (first frame only sets movement speed; subsequent frames integrate at `500 / 60` px per update).
- `RL_FRAME_SKIP=4`: one `STEP 2` after equivalent warmup ended at x `275.000458`, matching the 4-frame result exactly (`dx = 0` between modes). Net movement over the step was `25.000046` px, matching 3 integrated frames at `500 / 60 = 25.0` px.
- Input test with `RL_FRAME_SKIP=4` and fixed timestep still passed right movement, jump (min y delta `-369.9918`), and attack (`logic=True, attack=True`), and exited 0 on `CLOSE`.

Other checks:

- Default `RL_FRAME_SKIP` when unset logged `frame_skip=4` and completed 30 timed steps at `735.88 steps/s` / `2943.52 updates/s` (no render), clean exit 0.
- Normal launch without `RL_AI`: `timeout 8 mono ... --seed 12345 --start-castle` stayed alive until timeout (exit 124), with no bridge/AI log lines.
- Abrupt Python disconnect: game logged `[RL] Python client disconnected; exiting game.` and exited status 0.

### Notes

- Edge inputs are applied on the first fixed update of a `STEP` and remain held for the rest of that step; to retrigger an edge action, send a release step (e.g. `STEP 0`) before pressing again.
- Because vsync is disabled in AI mode, even `RL_NO_RENDER=0` can play back much faster than real time. Rendering is still available for visual inspection when needed.
- Loading screen level creation runs on a background thread, so the number of warmup steps before the player is controllable can vary in wall-clock time; use `--warmup-ready` in smoke tests and deterministic reset handling in Phase 5.
- Phase 5 has not been started.

## 2026-12-18 18:18:59 EET

Branch: `rl-env`  
Commit: `2b4b69f` — `Add Phase 3 RL action input injection and test`

### Summary

Implemented Phase 3: when `RL_AI=1`, logical gameplay input is now driven by discrete actions sent through `STEP <action>` instead of keyboard/gamepad input. Edge (`JustPressed`) and held (`Pressed`) states are tracked separately so jump height and repeated held actions work correctly. When `RL_AI` is unset, original hardware input behavior is unchanged. Phase 4 has not been started.

### Files changed

- `InputSystem/InputMap.cs`
  - Added static `RLInputPressedOverride` and `RLInputJustPressedOverride` delegates.
  - `InputMap.Pressed(int)` and `InputMap.JustPressed(int)` return the override result when set; otherwise they fall through to the original gamepad/keyboard logic.
- `RogueCastle/src/RL/RLBridge.cs`
  - Installs the `InputMap` overrides in `Initialize()` only when `RL_AI=1`.
  - Maps discrete actions 0–11 to held logical buttons: noop, left, right, jump, attack, left+jump, right+jump, left+attack, right+attack, down+attack, dash right, spell. These are routed to `InputMapType.PLAYER_*` ids (`LEFT1/2`, `RIGHT1/2`, `JUMP1/2`, `ATTACK`, `DASHRIGHT`, `DOWN1/2`, `SPELL1`; mappings for block/up/dash-left exist but are not assigned by the current action table).
  - Tracks `m_currentButtons`, `m_previousButtons`, and `m_justPressedButtons` per `STEP`: `Pressed` reflects held buttons and `JustPressed` is only true on the first step where a button transitions from up to down. Repeating an action keeps it held; releasing and pressing again produces a new edge.
  - Observation `info` now also includes diagnostics used by the test: `logic` (current logic set active), `attack` (attack logic set active), and `locked` (player controls locked).
  - `RESET`/`CLOSE` reset input state as well.
- `RogueCastle/src/Game Objects/Player/PlayerObj.cs`
  - Added `IsLogicSetActive` and `IsAttacking` read-only properties for observation/test verification.
- `rl/input_test.py` (new, executable)
  - Connects to the bridge, sends `STEP 0` until the castle finishes loading and the starting-room intro unlocks controls, then verifies repeated `STEP 2` moves right, `STEP 3` jumps, and `STEP 4` starts the attack logic set; prints observations and sends `CLOSE`.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

Input test with game running:

```bash
RL_AI=1 RL_PORT=5565 timeout 90 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/input_test.py --port 5565
```

Result:

- Warmup waited 167 noop steps for loading and the starting-room intro to finish (`locked=False`), observation `[253.698929, 620.210754, 100]`.
- Repeated `STEP 2` (20 steps): x increased `253.698929` → `332.87027` (`delta=79.1713`), confirming right movement.
- Repeated `STEP 3` (12 steps): y decreased from baseline `620.1879` to `520.5661` (`delta=-99.6218`), confirming jump.
- After landing, one `STEP 4` reported `logic=True`, `attack=True`, confirming the weapon swing started.
- `CLOSE` produced a clean server disconnect and the game exited with status 0. Deterministic layout remained `115 rooms, hash D72DF534`.

Normal-mode check:

```bash
timeout 8 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle
```

Result: game stayed alive until timeout (exit 124); no bridge messages were logged.

### Notes

- During `--start-castle`, the generated castle begins with the starting-room intro (`StartingRoomObj.OnEnter`) which locks controls and auto-walks the player right for about a second. Tests must wait for `locked=false` before expecting injected actions to move the player; this is expected existing game behavior and may be skipped during reset/menu work in Phase 5.
- Action `10` maps to right dash (`PLAYER_DASHRIGHT`); dashing itself requires the dash ability/rune, so it is a no-op for a fresh Knight without that ability.
- Frame skipping is not implemented yet; Phase 4 must drive held/edge state per fixed game frame when one `STEP` spans multiple updates.

## 2026-12-18 17:47:18 EET

Branch: `rl-env`  
Commit: `4385f2e` — `Add Phase 2 TCP bridge skeleton and smoke test`

### Summary

Implemented Phase 2: a localhost TCP bridge gated behind `RL_AI=1`, plus a smoke test script. Phase 3 has not been started.

### Files changed

- `RogueCastle/src/RL/RLBridge.cs` (new)
  - When `RL_AI=1`, starts a `TcpListener` on `127.0.0.1:RL_PORT` (default `5555`) and blocks on accept until Python connects.
  - Parses newline-delimited UTF-8 commands: `RESET <seed>`, `STEP <action_int>`, `CLOSE`.
  - Emits one JSON line per processed frame: `obs` = `[player x, player y, current health]`, `reward` = `0.0`, `done` = `false`, `truncated` = `false`, and `info` with `step` and `action`.
  - Uses invariant-culture float formatting, 30 s read/write timeouts, and logs/exits cleanly on disconnect, socket error, or `CLOSE`.
  - `RESET` is parsed and logged only; actual reset logic is deferred to Phase 5.
- `RogueCastle/src/Game.cs`
  - Calls `RLBridge.Initialize(this)` at the end of `Initialize()`.
  - Guards the main `Update()` with `RLBridge.AIEnabled`: consumes the pending command at frame start, sends the observation after processing, then blocks for the next command.
  - Adds an `OnExiting()` override to release bridge resources.
  - No bridge behavior runs when `RL_AI` is unset.
- `rl/smoke_test.py` (new, executable)
  - Connects with retries, sends `STEP 0` 100 times, prints observations, sends `CLOSE`, and verifies the server closes the connection.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

Smoke test with game running:

```bash
RL_AI=1 RL_PORT=5555 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle &
python3 rl/smoke_test.py --port 5555 --steps 100
```

Result: 100 observations received and printed (first `[1, 1, 100]`, last `[230.899216, 620, 100]`); `CLOSE` sent, server closed connection cleanly, and the game exited with status 0. The game log confirmed the same deterministic layout (`115 rooms, hash D72DF534`).

Additional checks:

- Abrupt socket close after `RESET 42` and `STEP 7`: game logged `[RL] RESET 42 received (reset logic deferred to Phase 5).` then `[RL] Python client disconnected; exiting game.` and exited with status 0.
- Without `RL_AI`: `timeout 6 mono ... --seed 12345 --start-castle` stayed alive until timeout (exit 124) and no bridge messages were logged.

### Open questions

- `RESET <seed>` parsing is ready, but skipping menus and cleanly rebuilding the run remains Phase 5 work.
- Frame timing is still real-time based; deterministic fixed timestep and render skipping remain Phase 4 work.

## 2026-12-18 17:40:44 EET

Branch: `rl-env`  
Commits: `e46a394` — `Add Phase 1 RL reconnaissance report`; `40e0d53` — `Make README specific to RogueLegacyAI fork`

### Summary

Completed Phase 1 (read-only recon) of the RL environment plan and documented the fork.

- Added `RL_RECON.md`, covering all 10 Phase 1 questions with exact source paths and line numbers: project frameworks, game loop/timing, input, screens, player, enemies, projectiles, rooms/transitions, new-run/new-heir flow, gold and death.
- Rewrote `README.md` to describe this fork and its current fixed-seed / direct-castle launcher options.
- No game source files were changed in Phase 1.

### Key recon findings

- Game/engine projects target `net40`; no `<LangVersion>` override. New files under `RogueCastle/src/RL/` are compiled automatically by SDK globbing.
- `Game.Update` (`RogueCastle/src/Game.cs:636`) clamps slow frames using 1/40 s forced `GameTime` objects and updates the static `Game.TotalGameTime`; `IsFixedTimeStep = false`.
- Logical input actions are answered by `InputMap.JustPressed` / `Pressed` (`InputMap.cs:79`, `:124`); `PlayerObj.InputControls()` is at `PlayerObj.cs:737-1229`, with a few direct `InputManager` checks elsewhere.
- Castle gameplay runs in `ProceduralLevelScreen`; room transitions are detected in `CheckForRoomTransition` (`ProceduralLevelScreen.cs:1190-1448`).
- Player death enters `PlayerObj.HitPlayer` → `Kill()` → `RunGameOver()` → `GameOverScreen`, which persists post-death flags before returning to title/lineage.
- Gold is awarded in `ItemDropObj.GiveReward` (`ItemDropObj.cs:89-147`), where `Game.PlayerStats.Gold` is incremented at `:103`.

### Verification performed

Build:

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: build succeeded with 0 errors and 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`).

Run check:

```bash
timeout 12 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle
```

Result: game stayed running until timeout; level creation succeeded with `[RL] Level layout: 115 rooms, hash D72DF534`. Only pre-existing turret-delay warnings were printed.

### Notes

- Full recon details and Phase 2+ risks are in `RL_RECON.md`.
- Phase 2 has not been started.

## 2026-12-18 13:50:20 EET

Branch: `rl-env`  
Commit: `f000db4` — `Add fixed-seed and direct-castle launch options`

### Summary

Added CLI options to start Rogue Legacy 1 directly in a newly generated castle with a fixed procedural layout seed. This is intended to support reproducible runs for later AI/RL training.

### New CLI options

- `--seed <int>` / `--seed=<int>`: seeds the game RNG immediately before procedural castle creation.
- `--random-seed`: picks a random seed and logs it.
- `--start-castle`: skips splash/title/lineage and starts a fresh castle run directly with saving disabled.

Example:

```bash
cd RogueCastle/bin/x64/Debug/net40
mono RogueLegacy.exe --seed 12345 --start-castle
```

### Files changed

- `DS2DEngine/src/CDGMath.cs`
  - Added `CDGMath.SetSeed(int seed)` to replace the global `Random` instance with a seeded one.
- `RogueCastle/src/RL/RLStartup.cs` (new)
  - Parses the new CLI options.
  - Applies startup flags after retail defaults (`--start-castle` sets `LOAD_SPLASH_SCREEN = false`, `LOAD_TITLE_SCREEN = false`, `RUN_TESTROOM = false`, `RUN_TUTORIAL = false`, `DISABLE_SAVING = true`).
  - Creates fresh Knight `PlayerStats` for direct-castle mode and starts at full health/mana.
  - Applies the fixed seed before `LevelBuilder2.CreateLevel(...)`.
  - Logs the seed, layout hash, and room count when a seed is active.
- `RogueCastle/src/Program.cs`
  - Calls `RLStartup.TryParse(args)` after the retail flag overrides.
  - Keeps the old single-argument testroom behavior only when no RL CLI options are supplied.
- `RogueCastle/src/Game.cs`
  - Calls `RLStartup.StartCastleRun()` on the first update when `--start-castle` is set.
- `RogueCastle/src/Screens/LoadingScreen.cs`
  - Seeds RNG immediately before both procedural castle creation paths.
  - Logs the generated layout hash for verification.

### Normal behavior preserved

- Launching without the new options follows the original startup path.
- `--seed` alone does not skip the splash/title screens; the seed is applied when the castle is generated.
- Direct-castle mode disables saving so it does not overwrite normal saves.

### Verification performed

Build:

```bash
dotnet build -c Debug RogueLegacy.sln
```

Result: build succeeded with 0 errors and 0 new warnings.

Determinism checks:

- `--seed 12345 --start-castle`: `115 rooms, hash D72DF534`
- `--seed=12345 --start-castle`: `115 rooms, hash D72DF534`
- `--seed 54321 --start-castle`: `119 rooms, hash A4AAE404`
- `--random-seed --start-castle`: successfully selected and applied a random seed.
- Normal launch without options: no errors.
- `--seed nope --start-castle`: exits cleanly with `Invalid --seed. Usage: --seed <int>`.

### Notes

- In this environment, `/home/nuuttisir/projects` is a symlink to `/mnt/developmentSSD/projects`. Building or running with the absolute `/mnt/developmentSSD/projects/RogueLegacy1` path worked reliably; relative invocation through the symlink caused MSBuild resource-path naming issues on this machine.
- `plan.md` remains untracked and was not included in the commit.
