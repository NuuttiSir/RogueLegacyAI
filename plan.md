# PROJECT BRIEF: Reinforcement-learning environment for Rogue Legacy 1 (C#/FNA)

## 0. Context
- Repo: <REPO_PATH> (Rogue Legacy 1 source, C#, built on FNA).
- It already builds and runs on Linux. Run command: <HOW_I_RUN_IT, e.g. `cd RogueCastle/bin/x64/Debug/net40 && mono RogueLegacy.exe`>
- The Content folder (game assets) is copied into the build output manually. NEVER commit it or any game assets. The code license is non-commercial; keep this project hobby/non-commercial.
- GOAL: Make the game controllable by a Python Gymnasium environment so an RL algorithm (PPO via Stable-Baselines3) can learn to play. Architecture:

  [Rogue Legacy (modded C#, TCP server)] <-- localhost TCP, newline-delimited text --> [Python Gymnasium env + PPO]

## 1. Ground rules
1. Work on a new git branch: `git checkout -b rl-env`. Commit after every phase with a clear message.
2. Do NOT guess class, method, or field names. Find them with grep/reading code first. If something isn't found, say so and ask.
3. The game must behave EXACTLY as before when AI mode is off. All RL code is activated only if the environment variable `RL_AI=1` is set. Other env vars: `RL_PORT` (default 5555), `RL_NO_RENDER=1`, `RL_FRAME_SKIP` (default 4), `RL_SEED`.
4. Put new C# code in a new folder `RogueCastle/src/RL/` (check how the csproj includes files; add them if needed). Keep edits to existing files small and mark each with a `// RL:` comment.
5. FIRST check the TargetFramework in the csproj files (the build output folder suggests net40). If it is net40, avoid APIs that don't exist there: no System.Text.Json, no async/await. Use plain blocking System.Net.Sockets and build JSON by string concatenation. Always format floats with CultureInfo.InvariantCulture.
6. After every phase, stop and report: files changed, how to test, what worked, open questions. Don't start the next phase until asked.
7. Never leave the game hanging if Python disconnects: on socket error, log it and exit the game cleanly.

## PHASE 1: Recon (read-only, no code changes)
Create `RL_RECON.md` answering these, with file paths and line numbers:
1. csproj TargetFramework and C# language version.
2. The main Game class, its Update and Draw methods, and how the game's clock/GameTime is used (`IsFixedTimeStep`, `TargetElapsedTime`, `SynchronizeWithVerticalRetrace`, any use of `gameTime.ElapsedGameTime`).
3. How player input is read. Find every place that checks keys/buttons (search: Input, InputMap, KeyDown, Pressed, Held, GamePad). List the logical actions (left, right, up, down, jump, attack, dash, spell, class ability) and the function that answers "is action X pressed/held this frame?"
4. The screen/state system: how screens are created, switched, and what screen is active during gameplay in the castle (search: ScreenManager, ProceduralLevelScreen, TitleScreen, LineageScreen, SkillScreen).
5. The player class (search: PlayerObj): fields for position, velocity, health, max health, mana, whether it is on the ground, facing direction, and where damage is taken (method names).
6. Enemy classes (search: EnemyObj): position, health, type, and where they take damage and die.
7. Projectiles (search: ProjectileObj).
8. How the current room is stored (room bounds, terrain/platform objects) and how the player moves between rooms.
9. How a new game / new run is started from the menus, step by step (title -> lineage/heir select -> castle). What state must be reset when the player dies and a new heir starts.
10. Where gold is collected and where the player dies.
Also run the game once, note any console output, and confirm the build/run steps work.

## PHASE 2: TCP bridge skeleton
1. Create `RLBridge.cs` (static class). If `RL_AI=1`, on startup listen on 127.0.0.1:RL_PORT and block until Python connects.
2. Protocol (UTF-8 text, one message per line):
   - Python -> game: `RESET <seed>` | `STEP <action_int>` | `CLOSE`
   - Game -> Python: one JSON line, e.g. `{"obs":[...floats...],"reward":0.0,"done":false,"truncated":false,"info":{...}}`
3. In the main Update method (guarded by AI mode): after processing, send the current state, then block until a command line arrives and store it.
4. For now, `obs` can be just [player x, player y, health]. `reward` = 0.
5. Test: write `rl/smoke_test.py` that connects, sends `STEP 0` 100 times, and prints the obs. Confirm the game stays responsive and exits cleanly on `CLOSE`.

## PHASE 3: Input injection
1. In the input code found in Phase 1, add a static `RLBridge.CurrentAction` check: when AI mode is on, the "is action pressed/held" functions return values derived from the current action instead of the keyboard/gamepad. When AI mode is off, original behavior.
2. Initial discrete action table (adjust to what the game actually supports):
   0 noop, 1 left, 2 right, 3 jump, 4 attack, 5 left+jump, 6 right+jump, 7 left+attack, 8 right+attack, 9 down+attack, 10 dash, 11 spell
3. Check the difference between "pressed this frame" (edge) and "held" (level) in the game's input system. Jump height may depend on holding. Keep a held-state plus a one-frame pressed-flag when an action starts, so both work.
4. Test: from Python send `STEP 2` repeatedly and confirm the player runs right (obs x increases); `STEP 3` makes it jump; `STEP 4` swings the weapon. Print obs to verify.

## PHASE 4: Lockstep timing and speed
1. Make stepping deterministic: one Python `STEP` = `RL_FRAME_SKIP` game updates with the same action, each using a fixed delta time of 1/60 s regardless of real time. Find every place the game uses elapsed time and make sure it uses the fixed value in AI mode.
2. In AI mode set `IsFixedTimeStep = false` and `SynchronizeWithVerticalRetrace = false` so the game runs as fast as the CPU allows.
3. If `RL_NO_RENDER=1`, skip the actual drawing in Draw (but keep the graphics device alive; FNA still needs it). Keep Update running.
4. Disable audio in AI mode if it causes slowdowns or errors.
5. Test: measure steps/second with the smoke test. Report the number (goal: well above real-time 60 fps).

## PHASE 5: Reset / skip menus (most difficult; do it incrementally)
1. Implement the `RESET <seed>` command: skip title/lineage screens and start a fresh run in the castle with a fixed class and fixed starting stats. Seed the random number generators the game uses (find them) so the same seed gives the same castle.
2. Handle player death inside a run: do NOT show the game-over/lineage flow; just mark `done=true` and wait for the next RESET.
3. Make sure RESET fully cleans up the previous run (no leaked objects, no stale enemies/projectiles, no leftover screens).
4. Test: loop 200 resets with random actions in between. No crashes, no slowdown, no memory growth. Same seed gives same starting room.
5. If a full-castle reset is too hard, report back and propose a fallback (e.g., load a single fixed room).

## PHASE 6: Observation vector
Define in `RL_OBS_SPEC.md`, fixed length, normalized to roughly [-1, 1]:
- Player: x, y (relative to room bounds), vx, vy, hp/maxhp, mp/maxmp, on_ground, facing, attack-ready flags
- Nearest 5 enemies (sorted by distance): dx, dy (relative to player, divided by a fixed scale), hp fraction, type id; zero-pad if fewer
- Nearest 5 projectiles that can hurt the player: dx, dy, vx, vy; zero-pad
- Local terrain: a grid around the player (e.g. 11 wide x 7 tall tiles) of solid=1/empty=0 built from the room's terrain objects
- Room info: distance to each door/exit if available
The Python side must read the observation length from the first reset so the spec can change without edits in two places.

## PHASE 7: Reward and termination
1. Compute reward in C# and send the total plus a breakdown in `info`.
2. Starting reward (tunable via a single config class): +damage dealt to enemies (scaled), -damage taken (scaled), +gold collected (small), +entering a new room (medium), -death (large), -0.001 per step.
3. `done` when the player dies. `truncated` after a max step count (default 5000 agent steps) or if the player is stuck (no position change and no events for N steps).
4. Hook damage/gold/room events at the exact methods found in Phase 1; don't poll in a way that misses events.
5. Test: manual play via a script confirms each reward component fires at the right time.

## PHASE 8: Python package
Create `rl/` with a virtualenv and `requirements.txt`: gymnasium, numpy, stable-baselines3, torch, tensorboard.
1. `rogue_env.py`: class `RogueLegacyEnv(gymnasium.Env)`:
   - Launch the game subprocess with the env vars above (optionally wrapped in `xvfb-run -a` on headless machines), pick a free port, connect with retries.
   - `reset(seed)`, `step(action)`, `close()` per the protocol. Always kill the subprocess in `close()` and on exceptions.
   - Action space Discrete(12); observation space Box sized from the first reset.
2. Check with `stable_baselines3.common.env_checker.check_env`.
3. `random_agent.py`: runs 10 episodes with random actions and prints returns and steps/sec.
4. `train.py`: PPO ("MlpPolicy"), `SubprocVecEnv` with N parallel game instances (each its own port), TensorBoard logging, checkpoints every 100k steps, resume from checkpoint.
5. `evaluate.py`: loads a model, plays with rendering ON (`RL_NO_RENDER=0`, real-time speed) so I can watch it.

## PHASE 9: First training goals (curriculum)
1. Easy goal first: survive and damage enemies in the starting area. Train, view reward curves, report.
2. Then add room-exploration reward. Look at recorded episodes for exploits (e.g. standing in a corner, farming a single enemy) and propose reward fixes instead of silently changing weights.

## Common pitfalls to watch for
- Float formatting with the wrong culture (commas) breaking JSON.
- Game blocking forever on the socket when Python crashes (add timeouts).
- Frame-skip hiding short inputs (like jump taps).
- Menus or dialogs popping up and trapping the agent (tutorial text, chests, fairy rooms, shops). Auto-dismiss or avoid them.
- Zombie game processes left running after training; make sure `close()` kills them.

Start with PHASE 1 only. When finished, show me RL_RECON.md and wait.
