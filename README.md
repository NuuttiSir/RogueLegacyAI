# Rogue Legacy AI

This is a personal fork of the [Rogue Legacy 1 source code](https://github.com/flibitijibibo/RogueLegacy1), set up for reproducible runs and, eventually, a Python reinforcement-learning environment.

The current focus is the `rl-env` branch, which is the default branch. It adds a fixed-seed / direct-to-castle launcher so the generated castle layout can be reproduced between runs.

## Current additions

- `--seed <int>` / `--seed=<int>`: seed procedural castle generation.
- `--random-seed`: choose and log a random seed.
- `--start-castle`: skip splash/title/lineage, create a fresh Knight run, and start directly in the castle.
- Layout hash logging so the same seed can be checked across launches.

See [CHANGES.md](CHANGES.md) for the exact changes and verification results. The longer-term RL plan is in [plan.md](plan.md).

## What is not included

This repository contains source code only. It does **not** contain, and must not be used to distribute:

- Rogue Legacy game assets / the `Content` folder
- The content project
- FNA native runtime libraries
- Build output (`bin/`, `obj/`) or compiled binaries

Those files are intentionally ignored by `.gitignore`. You need your own copy of the game assets and the appropriate FNA native libraries to run it.

## License

Rogue Legacy's source code is released under a specialized, non-commercial-use license. See [LICENSE.md](LICENSE.md). This fork is a hobby/non-commercial project and does not grant any additional rights to the original game or its assets.

## Build environment

Use the FNA build environment:

https://fna-xna.github.io/docs/1%3A-Setting-Up-FNA/

The project references FNA from a sibling directory, so clone it next to this repository:

```bash
mkdir -p ~/projects
cd ~/projects

git clone --recursive https://github.com/FNA-XNA/FNA.git
git clone https://github.com/NuuttiSir/RogueLegacyAI.git

cd RogueLegacyAI
dotnet build -c Debug RogueLegacy.sln
```

The build output is:

```text
RogueCastle/bin/x64/Debug/net40/
```

If the build fails to find `FNA.NetFramework.csproj`, make sure the `FNA` checkout is a sibling of this repository.

## Runtime setup

Copy the required files into the output folder manually:

1. Copy your personal Rogue Legacy `Content` folder to `RogueCastle/bin/x64/Debug/net40/Content`.
2. Copy the appropriate FNA native libraries from [fnalibs-dailies](https://github.com/FNA-XNA/fnalibs-dailies) next to `RogueLegacy.exe`.

These runtime files are deliberately not tracked by git.

## Run normally

```bash
cd RogueCastle/bin/x64/Debug/net40
mono RogueLegacy.exe
```

## Run with a fixed castle seed

Start directly in a freshly generated castle:

```bash
mono RogueLegacy.exe --seed 12345 --start-castle
```

Equivalent seed syntax:

```bash
mono RogueLegacy.exe --seed=12345 --start-castle
```

Pick a random seed and log it:

```bash
mono RogueLegacy.exe --random-seed --start-castle
```

Seed the castle while keeping the normal splash/title flow:

```bash
mono RogueLegacy.exe --seed 12345
```

When a seed is active, the game logs a line like:

```text
[RL] Level layout: 115 rooms, hash D72DF534
```

The same seed should produce the same room count and hash. Different seeds should produce a different layout.

## Branches and remotes

- `rl-env` — current work; default branch on GitHub.
- `main` — upstream baseline.
- `upstream` — original `flibitijibibo/RogueLegacy1` repository.

## Credits

Original Rogue Legacy source code by Cellar Door Games, released by flibitijibibo:

https://github.com/flibitijibibo/RogueLegacy1

The original level editor is available here, though it is no longer compatible with the latest game version:

https://github.com/flibitijibibo/RogueCastleEditor
