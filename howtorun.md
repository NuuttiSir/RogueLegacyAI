# How to run Rogue Legacy RL training

All commands below assume this repository is at:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
```

## Quick start: full training command

Make sure the C# game is built and the Python virtualenv exists (they are already set up in this workspace):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
dotnet build -c Debug RogueLegacy.sln
rl/.venv/bin/python rl/train.py
```

With the current defaults this launches 4 parallel game instances, shows **one rendered game window** (the rest run in the background/no-render), uses fixed seed `1` for every env and episode, auto-walks straight right through the first two intro rooms, trains for `20,000` timesteps, saves checkpoints every `10,000` steps, and writes TensorBoard logs. Add `--imgui` to show the **Dear ImGui reward window** with live reward breakdown.

For the full table of rewards/losses and their values see [`REWARDS.md`](REWARDS.md).

Default outputs:
- TensorBoard events: `rl/runs/<run-name>_<number>/`
- Checkpoints: `rl/checkpoints/<run-name>_<timesteps>_steps.zip`
- Final model: `rl/checkpoints/<run-name>_final.zip`

(These output folders are gitignored.)

## Common training variations

Longer training:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --total-timesteps 100000 --checkpoint-freq 10000
```

Watch the newly trained model play automatically in real time after training finishes:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --watch-after
```

(Use `--watch-after-episodes 3` for more episodes; this runs at real-time speed, so it blocks until the watch finishes or you Ctrl+C it.)

Watch the **best-reward model** (highest rolling mean episode reward) after training instead of the final model:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --watch-after-best
```

The **all-time best model** is saved automatically as `rl/checkpoints/<run-name>_best.zip`, with its score stored in `<run-name>_best.json`. It is only overwritten when a later rollout beats the best `rollout/ep_rew_mean` seen across all previous runs/resumes with that `--run-name`; resuming or starting a worse run will not replace it. If metadata is missing (older checkpoints), the next training run scans `<run-name>_best.zip`, `<run-name>_*_steps.zip`, and `<run-name>_final.zip` and restores the highest recorded score. Options:

```bash
# watch best model for 2 episodes, max 500 agent steps each
rl/.venv/bin/python rl/train.py \
  --watch-after-best \
  --watch-after-episodes 2 \
  --watch-after-max-steps 500
```

Resume from the latest checkpoint:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --resume latest --total-timesteps 20000
```

Resume from a specific checkpoint:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py \
  --resume rl/checkpoints/phase9_clean_final.zip \
  --total-timesteps 20000
```

Fastest training, no visible game window:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --no-watch
```

Visible game at true real-time speed (much slower training):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --watch-realtime
```

Change which env is rendered:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --watch-rank 1
```

Watch all 4 env windows at once (add `--watch-realtime` for normal playback speed):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --watch-all --watch-realtime
```

AI windows are always windowed (the `Fullscreen=True` setting in
`~/.config/RogueLegacy/GameConfig.ini` is ignored for AI runs). `--watch-all`
tiles them in a 2×2 grid using `--watch-size` (default `880x480` each, so the
four fit comfortably on a 4K screen). Change window size with e.g.
`--watch-size 960x524`; single-window watching and `evaluate.py` also accept
`--window-size WIDTHxHEIGHT`.

Train without room-entry reward (`combat` mode):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --reward-mode combat
```

Control enemies with `--enemies` (`normal` = vanilla AI, `static` = frozen at their
spawn spot with no AI or attacks, `none` = all enemies removed and never spawned):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --enemies static
rl/.venv/bin/python rl/train.py --enemies none
```

The same flag is accepted by `evaluate.py` and by `train.py`'s post-training watch.

Use different random level seeds per env/episode (default is fixed same seed everywhere):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --vary-seeds
```

Add an entropy bonus to keep exploration from collapsing into a repeatable twitch loop:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --vary-seeds --ent-coef 0.005 --run-name training_v2
```

Recommended retrain after an anti-loop reward change: use varied seeds and a small entropy bonus, and evaluate on multiple seeds instead of only the single seed-0 training return:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py \
  --vary-seeds \
  --ent-coef 0.005 \
  --n-envs 8 \
  --total-timesteps 500000 \
  --checkpoint-freq 10000 \
  --run-name training_v2 \
  --no-watch
```

Start from the hub instead of auto-walking right through the two intro rooms:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --guide-right-rooms 0
```

Run more/fewer parallel game instances:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --n-envs 4
```

See every training option:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/train.py --help
```

## Does training continue automatically from the last run?

No. Running `rl/.venv/bin/python rl/train.py` **without `--resume` starts a brand-new PPO model from zero** every time. Existing checkpoints stay on disk, but they are not loaded automatically (and using the same `--run-name` can overwrite checkpoint files with the same step names).

To continue training from where you left off, always pass `--resume`:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
# Resume from the newest .zip in rl/checkpoints
rl/.venv/bin/python rl/train.py --resume latest --total-timesteps 20000

# Or resume from a specific checkpoint
rl/.venv/bin/python rl/train.py \
  --resume rl/checkpoints/phase9_clean_20000_steps.zip \
  --total-timesteps 20000 \
  --run-name phase9_continue
```

When resuming, `--total-timesteps` means **additional** timesteps to train (the saved timestep count is kept).

## Important training defaults

- `--n-envs 4`
- `--total-timesteps 20000` (kept short for fast iteration)
- `--checkpoint-freq 10000`
- `--seed 1` with fixed seed mode (every env and every episode uses seed 1)
- `--guide-right-rooms 2` (auto-walk straight right through the two intro rooms)
- `--frame-skip 4` (each agent step = 4 fixed 1/60 s updates)
- `--n-steps 2048`, `--batch-size 512`, `--n-epochs 10`, `--learning-rate 3e-4`, `--ent-coef 0.01`
- `--net-arch 512,512` (separate pi/vf MLP hidden layers, sized for the 3236-float observation), `--target-kl 0.03` (PPO KL early stop)
- `--reward-mode full`
- `--watch` enabled by default, rendering env rank 0 (`--watch-all` renders and 2×2-tiles every env window; `--no-watch` disables rendering; `--watch-size WxH` defaults to `880x480`)
- `--imgui` disabled by default (pass `--imgui` to enable; `--no-imgui` is accepted for explicitness)

## View reward curves in TensorBoard

In another terminal:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/tensorboard --logdir rl/runs
```

Then open the URL TensorBoard prints (usually `http://localhost:6006/`).

Useful scalars:
- `rollout/ep_rew_mean` (episode return curve)
- `rollout/ep_len_mean` (episode length curve)
- `train/entropy_loss`, `train/value_loss`, `train/explained_variance`
- `time/fps`

## Watch / evaluate a trained model

Watch the newest saved model in `rl/checkpoints` play in real time:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/watch_latest.py
```

Useful options:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/watch_latest.py --episodes 2 --seed 0
rl/.venv/bin/python rl/watch_latest.py --max-steps 500
rl/.venv/bin/python rl/watch_latest.py --speed 2
```

`--speed 2` watches rendered playback at 2× real-time speed; `--speed 0.5` is slow motion.

Watching/evaluation can show the live Dear ImGui rewards window alongside the game: add `--imgui` to enable it (it is off by default; `--no-imgui` is accepted).

Rendered evaluation of the latest checkpoint (real-time speed):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/evaluate.py --model latest --episodes 3 --same-seed
```

Specific model:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/evaluate.py \
  --model rl/checkpoints/phase9_clean_final.zip \
  --episodes 3 \
  --same-seed
```

`evaluate.py` passes `RL_NO_RENDER=0` and real-time pacing so you can watch the game. Add `--speed 2` for 2× playback (e.g. `rl/.venv/bin/python rl/evaluate.py --model latest --episodes 3 --same-seed --speed 2`) or `--speed 0.5` for slow motion.

## Record episodes for exploit analysis

Record a model's episodes to JSONL:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/record_episodes.py \
  --model rl/checkpoints/phase9_clean_final.zip \
  --episodes 3 \
  --seed 0 \
  --same-seed \
  --out rl/runs/recorded_episodes.jsonl
```

Record random-policy episodes (no `--model`) with the same environment defaults:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/record_episodes.py \
  --episodes 3 \
  --seed 0 \
  --same-seed \
  --out rl/runs/random_recorded.jsonl
```

## Random-agent benchmark

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python rl/random_agent.py --episodes 10 --seed 0
```

## Reset all training outputs and start over

Deletes all models, TensorBoard runs, and recorded episodes (safe; all gitignored):

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rm -rf rl/runs rl/checkpoints rl/__pycache__
```

Then run the quick training command again:

```bash
rl/.venv/bin/python rl/train.py
```

## Rebuild / recreate the Python environment

Build the game:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
dotnet build -c Debug RogueLegacy.sln
```

Recreate the Python 3.13 environment and install dependencies:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rm -rf rl/.venv
uv venv --python 3.13 rl/.venv
uv pip install --python rl/.venv/bin/python -r rl/requirements.txt
```

Check the environment against Gymnasium/SB3:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
rl/.venv/bin/python - <<'PY'
import sys
sys.path.insert(0, "rl")
from rogue_env import RogueLegacyEnv
from stable_baselines3.common.env_checker import check_env
env = RogueLegacyEnv(seed=0, fixed_seed=True, guide_right_rooms=2)
try:
    check_env(env, warn=True)
    print("check_env OK:", env.observation_space, env.action_space)
finally:
    env.close()
PY
```

## Manual-play reward ledger (bonus)

To watch your own manual rewards live:

```bash
cd /mnt/developmentSSD/projects/RogueLegacy1
RL_REWARD_LOG=/tmp/rewards.log \
  mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe
```

In another terminal:

```bash
tail -f /tmp/rewards.log
```

## Cleanup check

If anything ever looks stuck, make sure no game processes are left behind:

```bash
pgrep -af RogueLegacy.exe
pkill -f RogueLegacy.exe
```
