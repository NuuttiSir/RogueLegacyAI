# Changes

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
