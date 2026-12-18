# Changes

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
