# Rogue Legacy RL Optimization Ideas

This is a brainstorm dump: practical speedups, training improvements, reward fixes, architectural changes, and stupid/impossible ideas. Nothing here is implemented unless stated; treat it as an idea menu, not a promise.

Legend:

- **Impact**: High / Medium / Low / Unknown
- **Effort**: Easy / Medium / Hard / Extreme / Impossible
- **Status**: `tested`, `measured`, `likely`, `speculative`, `crazy`, `impossible`

Current hardware/context (measured on this machine):

- CPU: AMD Ryzen 5 7600X (6 cores / 12 threads), 30 GB RAM
- GPU: AMD Radeon RX 7900 XTX, ROCm 10.2/HIP installed
- MLP PPO + 4 envs, no-watch: roughly **1,100–1,900 env steps/s** during training, ~**18s per 20k steps** in short runs
- Same code with one rendered watched env: roughly **500–600 env steps/s** (~2x slower)
- ROCm GPU PyTorch works (`torch.cuda.is_available() == True`) but 20k-step benchmark was **17.54s GPU vs 17.87s CPU** — no gain for the tiny MLP
- Each `RESET` currently rebuilds a whole procedural level; measured average reset was around **0.17s** in Phase 5/8 tests. With episodes often 300–1,000 steps, reset cost is a huge fraction of wall time.

---

## 1. Highest-leverage “do these first” ideas

1. **Train with `--no-watch --no-imgui`; only watch afterward** — Impact High, Effort Easy, tested. Watching/rendering roughly halves throughput; ImGui adds another callback/render cost.
2. **Make reset cheap / reuse the same level** — Impact High, Effort Medium/Hard, likely. `RLReset.StartFreshRun` rebuilds and disposes an entire ~115–118 room level and calls `GC.Collect()` every reset (~0.17s). Reset the player, enemies, item drops, doors, and room state in place for the same seed instead of regenerating the level. Could be one of the biggest throughput gains for short episodes.
3. **Cache/prebuild one fixed level and restore a saved state** — Impact High, Effort Hard, likely. For fixed-seed training, build the `ProceduralLevelScreen` once; snapshot mutable state (player, enemies, physics, event counters) and restore it on RESET. Or keep a pool of prebuilt level instances.
4. **Again: avoid level reload when only `RESET` seed repeats** — Impact High, Effort Medium, likely. The `--seed` default is now fixed for every env/episode; rebuilding identical geometry is wasted work.
5. **Increase `--n-envs` to 6–8 on this CPU** — Impact Medium/High, Effort Easy, likely. 4 envs leave some of the 12 threads unused; test 6 and 8. Going much beyond core saturation will just cause context switching.
6. **Use a Release build of the game** — Impact Medium, Effort Easy, likely. Current binary is `Debug/net40`; build Release (`dotnet build -c Release RogueLegacy.sln`) and benchmark the Mono game processes. Check whether FNA/content paths resolve correctly for the Release output.
7. **Silence console spam in AI mode** — Impact Medium/Low, Effort Easy, likely. Logs like `ERROR: Turret set with delay of 0. Shoots too fast.` repeat many times per reset. Suppress `Console.WriteLine`/`Console.Error` in AI mode or redirect at process creation (already DEVNULL if no `--game-log-dir`, but formatting still happens).
8. **Fix training/test economics first** — Impact High, Effort Easy, tested. The current runs are still reward-debugging runs, not final training runs. Don't burn 700k steps on a reward shape that is still changing; use 50k–200k diagnostic runs and evaluate deterministic + stochastic on multiple seeds.
9. **Profile where wall time actually goes** — Impact Unknown/High, Effort Easy, likely unmeasured. Sample CPU usage per process while training: Mono game workers vs Python main vs PyTorch. Use `perf`, `py-spy` (install in venv), `ps -o pcpu`, `/usr/bin/time -v`, timing logs around `env.step`, `env.reset`, `model.train()`, `model.predict()`.
10. **Grow the reset/caching change before exotic stuff** — Impact High, Effort Medium. If reset is 0.17s and episode is 300–500 steps, reset overhead is ~30–60% of throughput even before protocol/network costs.

---

## 2. RL algorithm / training hyperparameters

- **Tune `--n-steps`** (512 default): smaller = more frequent updates, more overhead; larger = better batch efficiency. Test 256/512/1024/2048.
- **Tune `--batch-size`**: 64/128/256/512; must fit rollout size (`n_steps * n_envs`).
- **Tune `--n-epochs`**: 1–10. For fast bug-fix iterations, 1–4 may be better throughput; for final learning, more epochs may improve sample efficiency.
- **Tune learning rate**: try 1e-4, 2e-4, 3e-4, 1e-3, and a linear/cosine schedule.
- **Tune entropy coefficient**: default 0.0; try 0.001–0.02. Current 13-action space can collapse too early; entropy bonus maintains exploration and may escape stand-still/down-jump loops.
- **Tune `gamma`**: try 0.95, 0.97, 0.99, 0.995. Long episodes (~3000–5000 steps) with 0.99 still discount distant death heavily; shorter gamma may make combat reward more immediate, longer gamma values survival/room progress more.
- **Tune `gae_lambda`**: 0.9/0.95/0.97/1.0; smaller reduces value variance from sparse/delayed deaths, larger reduces bias.
- **Reward normalization / scaling**: use PPO reward scaling or a Gym `VecNormalize`-like wrapper (though care with episode return reporting and evaluation). Current rewards range from `-100` to `+5`, which is a 20x difference between major components; value loss can blow up.
- **Observation normalization**: running mean/std normalization (`VecNormalize(norm_obs=True)`) can stabilize a 133-float feature policy with wildly different scales (normalized values are mostly `[-1,1]`, but distributions differ).
- **Advantage/value normalization**: verify SB3 PPO defaults; add value clipping / PopArt-style value normalization if implementing custom loop.
- **Try a smaller policy network** (e.g., `[32, 32]` or `[64, 64]` vs larger): smaller = faster but possibly lower ceiling; for a simple early skill, small may outperform.
- **Try a larger policy network** (`[128, 128]`, `[256, 128]`) with `VecNormalize`; may learn the enemy/room features faster, at extra CPU cost.
- **Separate actor and critic networks or different widths** — standard SB3 `MlpPolicy` already uses shared features for actor/critic by default? Check; separate trunks may reduce interference between value scale and policy.
- **Action distribution temperature / initial logits / orthogonal init gain** — test whether initial policy explores movement enough; current policy often collapses into `action 12` stuck loop.
- **Revisit action-edge handling**: attack/jump/down-jump are edge-triggered. Current discrete actions encode held buttons per step; alternating attack/noop is required. Try actions that alternate automatically, or action repeat with press-release sequences.
- **Use `RecurrentPPO` (LSTM policy)** — memory of recent frames/enemies/room loops may help; much slower CPU inference/batching.
- **Try A2C/ACKTR** — faster wall-clock per update on CPU, usually worse sample efficiency; maybe useful for diagnostic speed.
- **Try IMPALA/APPO/Ray RLlib** — asynchronous actors scale across many CPU game instances and multiple machines; heavy refactor, good long-term option.
- **Try off-policy algorithms** — Rainbow/DQN, TD3+BC, IQL/offline RL; more sample-efficient per environment step if replay works; discrete 13 actions fits Rainbow/DQN; stability more complex.
- **Try V-MPO / MPO / PPO with KL clipping** — possibly better for mixed-scale sparse/dense rewards.
- **Try evolution strategies / ARS / CMA-ES** — gradient-free, embarrassingly parallel, good for tiny MLPs and sparse/rugged reward landscapes; requires huge parallel evaluation to compete, likely too slow for long episodes, but worth tracking as a “different failure mode” experiment.
- **Try population-based training / hyperparameter sweeps** — vary reward weights, LR, gamma, network size; screen with short 50k–200k runs, then extend winners.
- **Try multiple independent seeds** — don't judge on a single seed; current fixed seed 0 overfits/anchors to that layout. Keep single seed for debugging, then evaluate on 5–20 level seeds.
- **Checkpoint selection based on evaluation, not just training rolling mean** — current best model is highest rolling `ep_rew_mean`; that can select a lucky high-variance training window. Add deterministic evaluation on N fixed seeds every X steps to choose true best.
- **Early stopping / plateau detection** — stop a run if `ep_rew_mean`/eval return hasn't improved for N rollouts; redirect compute to new hyperparams/rewards.
- **Curriculum over reward weights** — start with dense/forgiving shaping, gradually move to true reward; don't change weights silently mid-run without documenting.
- **Reward scale curriculum** — scale down big penalties early so value targets stay small, then introduce full death/backtrack penalties.
- **Auxiliary losses / multi-task heads** — predict next reward components, damage taken, enemy type, room novelty; representation learning can improve sample efficiency.
- **Distributional value head / IQN/C51** — maybe helps large negative/positive reward ranges; not in SB3 PPO out of the box.
- **Separate value heads per reward component** — train component values and combine; helps credit assignment across damage/gold/rooms/death.
- **Curiosity / intrinsic motivation** — ICM, RND, count-based exploration, novel-state bonus; could break the “stand still / down-jump” local optimum, but may create new exploits (farming novelty).
- **Action masking** — prevent impossible/useless actions (e.g., dash-left on Knight? check whether Knight can use it; block if never can block; down-jump only when on a drop-through ledge; attack when not locked). Requires observation/state features.
- **Action space simplification** — first train only `{noop, left, right, jump, left+jump, right+jump, attack, left+attack, right+attack}` without dash/spell/block/down-attack/down-jump; add actions in stages. Reduces 13-way exploration burden.
- **Macro actions** — higher-level actions like “run right for 4 steps”, “jump right”, “attack combo”, “drop through ledge”; higher-level PPO chooses macros, scripted controller handles timing.
- **Action repeat / frame skip** — broader `RL_FRAME_SKIP` (8/12/16) means fewer Python/bridge calls and PPO steps per game frame, but harder control precision; test game-steps/second and learning quality separately.
- **Model-based RL / Dreamer / world model** — learn a latent dynamics model and train policy inside it, periodically validate in real game; could give massive sample speedup if observation is Markov enough; hard to make accurate for Rogue Legacy physics.
- **MuZero-style planning** — use simulator for rollouts plus learned value policy; huge complexity, likely overkill.
- **MCTS / lookahead with the real game emulator** — clone/snapshot game states or replay actions to evaluate branches; too slow unless game snapshot/reset becomes ultra-fast.
- **Behavior cloning from scripted/human demonstrations** — collect thousands of transitions with a simple script or human playing, warm-start policy; then PPO fine-tune. Very promising for “go right, jump gaps, attack nearest enemy”.
- **DAgger / interactive imitation** — script/teacher labels states where PPO fails; loop policy→collect→retrain.
- **Offline RL / Decision Transformer** — pretrain on recorded trajectories/returns; can learn from human/scripted data without live game interaction; still needs fine-tuning.
- **GAIL / inverse RL** — learn reward from expert or preferred behavior; avoids hand-tuned reward exploits; complex and needs expert data.
- **Reward model from human rankings / RLHF** — show clips, ask preference; wildly impractical for every iteration, but a “human-in-the-loop reward” option.
- **Curriculum over game difficulty** — reduce enemy count/damage/disable traps in a custom easy arena, increase gradually; hard with unmodified game, easier by modifying room spawn tables or selecting seeds.
- **Self-play / league** — not really applicable (single-player), unless training a navigator vs an adversarial level generator.

---

## 3. Reward design, curriculum, and anti-exploit ideas

Current reward components: `damage_dealt`, `damage_taken`, `gold`, `room`, `death`, `backtrack`, `room_loop`, `step_penalty`. See `REWARDS.md`.

### Immediate reward-tuning ideas

- **Room discovery +5.0** is now strong. Verify whether it causes “rush rooms and ignore enemies” or “die fast after rooms”; evaluate per-room time and death rate.
- **Normalize / rescale huge penalties**:
  - `backtrack -100` is 20× room reward and 10× death. It can dominate value loss and cause huge return variance.
  - `room_loop -10 × visit_count` can explode in loops; consider cap per episode, or smaller base (-2/-5), or clamp total negative per episode.
  - `death -10` relative to `room +5`: two rooms offset one death; could make reckless rushing optimal if death is cheap.
- **Potential-based reward shaping** (Ng et al. 1999) for progress: e.g., `phi(s) = distance_to_right_door`, `new_room_entered`, health fraction; shaping `gamma*phi(s') - phi(s)` preserves optimal policy while giving dense signal. Hard to make exploit-proof but safer than raw x-progress reward.
- **Position/right-progress shaping**: small reward for moving right/down or toward a door, penalty for moving back; dangerous because agent can wiggle for reward and run into walls.
- **Door-approach reward**: reward shrinking distance to nearest unvisited right/next-door, or bonus when crossing an unvisited door; ties to room discovery rather than raw x.
- **New-room discovery reward tiering**: +5 for first new room, maybe +2 for second, diminishing returns by depth/room count; or higher for deeper rooms, to avoid rushing/rewarding shallow rooms.
- **Cap room reward per episode / per area**: prevents finding a cheap loop of new rooms; total exploration reward bounded.
- **Cap damage reward per enemy** — reward actual HP removed up to enemy max HP; avoid overkill damage gaming and reward re-damaging respawned enemies via room resets.
- **Per-enemy unique damage reward**: only first HP pool per enemy; resetting room and farming same enemy gives zero new damage reward.
- **Kill bonus** + small XP/level/room-clear bonus; currently only HP damage and gold; killing an enemy is mostly rewarded via damage. Add `+kill_bonus` once per enemy to make finishing enemies valuable.
- **No-reward for dummy/invulnerable targets** — already excluded; keep verifying with automated tests.
- **Starting hub exclusion** — already excluded; also verify all `StartingRoomObj`/shop/NPC interactions cannot yield reward.
- **Explore/exploit gates**: only start room/exploration rewards after first enemy room or after minimum progression; current guide starts after two intro rooms.
- **Time penalty / speed bonus** — current step penalty is tiny (`-0.001`); episode-limit truncation can encourage early stuck termination. Add a stronger stuck-truncation penalty or remove early truncation exploit (e.g., treat stuck timeout as `done` with penalty, or don’t penalize steps so long as episode ends only at death/max-step).
- **Episode-length normalization** — currently return is total undiscounted over up to 5000 steps; shorter episodes can look better due to less step penalty, creating stand-still/stuck exploit. Normalize comparison or penalize stuck truncation as failure.
- **Reward variance / scale**: use mean/std reward normalization per episode; clip per-step reward; separate raw metrics from shaped reward.
- **Survival bonus** — small positive reward per step alive (instead of negative step penalty), or bonus at checkpoints, to counter early termination.
- **Health-preserving reward** — small reward for HP fraction retained; penalty for damage fraction rather than raw HP (makes scaling invariant); current -0.02/HP scales with max HP.
- **Damage-taken cap or shield reward** — reward dodging/blocking if block action usable; currently Knight block may be unusable (obs shows `block_ready=0`), so don’t over-reward block until class/runes allow it.
- **Gold** is tiny (`0.001/gold`, 10 gold = +0.01); likely irrelevant vs +5 rooms. Could increase for early curriculum or remove to reduce noise.
- **Novelty/count-based exploration reward** — count unique visited rooms, unique enemies damaged/killed, unique room coordinates; reward first visits to each. Already partially `room` unique; add novelty over number of rooms/enemy types.
- **Intrinsic reward for trying new actions** — entropy bonus does this statistically; explicit action-novelty bonus risks dithering.
- **Immediate damage-dealt feedback**: `damage_dealt` currently only on actual HP loss; spells/sword hit detection may be rare. Reward “attack connects” separately from HP loss to teach aim/timing, then fade it out.
- **Aim/proximity shaping** — reward reducing distance to nearest visible enemy; penalty for moving away from enemies; danger: agent farms proximity without attacking; combine with attack bonus and decay.
- **Attack timing shaping** — reward pressing attack when an enemy is within weapon range; reward facing enemy while attacking. Requires obs features for range/facing or computing in C# event hook.
- **Dummy/tutorial skip** — guide currently skips two intro rooms; consider starting directly in first enemy room (permanently or during early training).
- **Room-entry penalty for backtracking to *any* previous room** — currently only derived `room_loop` with stage counts; test whether harsher or softer is better.
- **Prevent positive reward from room-looping via repeated door**: unique room reward already; verify no edge cases: starting room, hub, doors counted as same room coordinates? Add test for every room transition and resurrection/reset.
- **Reward cap per episode** — e.g., clip total positive reward, or scale reward by elapsed time; prevents unbounded farming even if a new reward exploit is found.
- **Randomize reward weights per training run / curriculum** — improves robustness? Could make comparisons hard; keep fixed for evaluation.
- **Multi-objective / constrained RL** — track separate reward components in info; use constraints (death rate, damage taken) via Lagrangian; easier to avoid one giant scalar summing incomparable goals.
- **Reward decomposition with separate value heads** — value each component separately, combine; improves credit assignment.
- **Hindsight/relabeling rewards** — for goal like “reach room”, relabel trajectories that reach later rooms as success; not straightforward in single-env PPO.
- **Episode return target** — specify target return for “not bad”; choose checkpoints by eval metrics, not raw training return.
- **Anti-farming audit** — periodically record deterministic and stochastic episodes; flag loops between 2 rooms, repeated backtrack, zero-damage high returns, standing still, attack dummy, room reward per 1000 steps.
- **Counterfactual baseline** — subtract return of an idle/noop policy from shaped reward; makes zero always baseline; risk of shaping errors.
- **Reward clipping** — clip per-step reward to e.g. `[-5, +5]` for PPO update while logging raw; huge negative backtrack would be clipped so gradient doesn’t explode, but still not large enough to instantly block; clipped + separate `done`.
- **Make backtrack a terminal event** — instead of `-100`, treat entering the first castle room as `terminated=True` with `-10`/`-100`; PPO bootstrapping stops and no further reward in that episode. This can be cleaner than huge negative value.
- **Encourage staying alive longer** — remove/minimize per-step negative penalty; the current tiny `-0.001` still makes early stuck truncation `-0.3` look better than exploring for 3000 steps (`-3.0`). This is a key reason early runs park/down-jump. Consider zero/positive step reward or a fixed termination penalty on stuck.
- **Punish useless jumping/down-jump loops** — action penalty (e.g. `-0.0005` per jump/attack?) or entropy regularization; risk of hurting needed jump/attack.
- **Movement progress without reward hacking** — use potential function based on shortest-path/map distance to next unvisited room/enemy; requires level graph extraction; better than raw x.
- **Gate rewards on alive/control state** — ignore events during intro/dialogue/pause to avoid misleading early rewards; current guide steps are hidden from PPO, good.
- **Manual curriculum reward modes** — `combat` (room reward masked), `combat+explore`, `full`; already `reward_mode=combat` exists; add stages for enemy-kill-only, survival-only, etc.
- **Remove gold/damage-noise rewards** in early stages; add later; simpler signal first.
- **Separate training reward from evaluation score** — train with shaping, evaluate on raw game score (rooms reached, enemies killed, gold, survival time) so reward bugs don’t fool you.
- **Automated exploit tests** — scripted dummy attack, door bounce, room bounce, stand-still; assert expected rewards in CI.
- **Set `done` vs `truncated` semantics carefully** — death `terminated`, max-step/stuck `truncated`; PPO handles bootstrap differently; currently truncation bootstraps? Check SB3/our VecEnv semantics; `done` in VecEnv is terminated OR truncated; SB3 may bootstrap timeouts. Verify `TimeLimit.truncated` flags. If stuck truncation bootstraps value, returning to corner could be reinforced indirectly; test and possibly mark stuck as terminated with penalty instead.
- **Reset rewards on death vs keep cumulative**: make clear whether episode return resets; GUI/logging consistency.

---

## 4. Observation / feature ideas

Current fixed 133-float obs (see `RL_OBS_SPEC.md`): player 12, 5 enemies × 4, 5 projectiles × 4, 11×7 terrain grid, 4 door distances.

- **Add enemy attack/behavior info**: facing, velocity, attack timers/cooldowns, type-specific attack state, whether stunned/invincible, distance to walls; current enemy obs has only `dx,dy,hp,type`.
- **Add projectile ownership/type/danger**: current hostile projectile obs has dx/dy/vx/vy; add radius, collision tag, time-to-hit, source enemy.
- **Add one-way/ledge/drop-through terrain info**: down+jump action exists, but obs terrain grid marks colliders only; agent can’t see which platforms are drop-through ledges. Add a second grid or per-cell flags: solid / one-way / hazard.
- **Add hazard/trap positions**: spikes/traps/projectile turrets often not in enemy slots or are terrain; explicitly expose hazard bounding boxes/distance.
- **Add room graph / door metadata**: door side and distance (already); add whether a door leads to a visited room, room coordinates/grid cell, level type, room name hash/one-hot, progress direction (right/up/down), number of remaining unvisited exits.
- **Add visit history / loop counters**: per-room visit count, total revisited count, last room id, time since last new room, stuck counter, current episode step; policy currently has to infer from frames (and no frame stack); exposing counters could make penalties predictable.
- **Add frame stacking / short history**: last 2–4 obs frames or player/enemy velocity/action history; MLP is memoryless; helps avoid repeated actions/oscillation.
- **Add previous action and cooldown timers**: current obs has `attack_ready/spell_ready/dash_ready/block_ready` but not exact cooldowns; include previous action one-hot and whether buttons were just pressed.
- **Add player stats**: class, spell type, attack damage, movement speed, can-drop flags, invincibility timer, dash charges, double-jump count; many affect available actions.
- **Add enemy list beyond 5 nearest**: current 5 nearest; rooms with many traps/enemies may be truncated; either increase to 8/10, sort by threat not distance, or include per-type one-hot.
- **Add projectile list sorting by time-to-impact**, not just distance; include velocity relative to player.
- **Terrain grid improvements**:
  - Increase resolution (e.g., 15×9 or 21×13), or center on player with finer cells.
  - Include floor/ceiling/ledge flags separately from solid.
  - Encode terrain bonus/penalty semantics (spikes vs wall).
  - Use cropped room image / CNN instead of flat 77 binary cells; captures shapes better but bigger model.
  - Cache terrain grid per tile cell to avoid recomputing 77 collision queries every step.
- **Raw screenshot pixels** — add a rendered RGB/gray frame (headless render needed) + CNN; huge bandwidth and CPU rendering cost; may learn visual patterns better but incompatible with current no-render speed.
- **Entity-centric / spatial transformer observation** — encode objects (player, enemies, projectiles, doors, hazards, platforms) as tokens + relational network; avoids hand-sorting nearest 5 and generalizes across room layouts.
- **Relative positions normalized by screen/room** — current normalized by 1320/room; check scales; maybe normalize by player speed/attack range.
- **Add distance to nearest health/mana pickup, chest, shop/NPC** — avoid unnecessary wandering; or exclude hub rewards.
- **Add room discovery/novelty mask**: bitset/map of visited rooms within level; agent learns exploration instead of looping.
- **Add stuck/loop indicator**: time since last new room, count of transitions in last 100 steps, same room repeated count.
- **Add "recent reward events" as input**: e.g., last step damage taken, room reward, loop penalty; helps agent understand negative reward causes (though policy only needs state, not reward for Markov optimality; can improve credit assignment).
- **Add goal-direction indicators**: arrow toward nearest unvisited room/door/enemy/boss; hand-engineered pathing hint.
- **Add full A* pathfinding distance** to next door/enemy instead of Euclidean dx/dy; expensive unless precomputed per room grid; huge navigation help.
- **Remove noisy features**: `terrain grid` costs compute every step; if not needed for early skill, drop or compress; evaluate feature ablation; keep door distance etc.
- **Quantize/discretize observations** or use embeddings for enemy/room types; reduce float payload; one-hot type instead of scalar type id.
- **Include numerical precision reduction**: send obs as float16 or quantized int16; minor network; protocol savings larger.
- **Avoid sending full obs during non-agent frames**; observation is only sent per step already.
- **Observation/action normalization constants**: current velocity scale 1000, relative 1320; verify collisions/attack ranges; wrong scales hurt learning.
- **Observe all enemies including existing state beyond current room?** Only current room relevant; maybe add next-room enemy preview? Not visible; cheating/planning aid.
- **Cheat/privileged observation for training**: read full game state (all enemies, hazards, gravity, room graph, trajectory) directly from C#; train teacher with privileged info, distill into 133-obs student. Huge potential; requires code.
- **Observation as graph + GNN/transformer** (entity-based) — strong for variable enemy/projectile counts; more effort.
- **World-state compression/autoencoder** — learn latent features from raw/obs; aux losses.

---

## 5. Action-space ideas

Current actions 0–12: noop, left, right, jump, attack, left+jump, right+jump, left+attack, right+attack, down+attack, dash right, spell, down+jump.

- **Verify every action is useful**: Knight cannot dash left/block? `dash_ready`/`block_ready` often 0; prune never-available actions during current class or mask them.
- **Asymmetric actions**: Check if Knight can use `action 10` (dash right) at all with starting loadout; obs shows `dash_ready=0` in test; if permanently zero for base knight, remove from action space or add rune/class.
- **Combined attack moves**: right+attack/left+attack exist; add up+attack, down+attack already, jump+attack? Air attacks maybe important; player can attack in air with action 4/7/8; add jump+attack combos if edge semantics tricky.
- **Separate movement and buttons**: factor action into horizontal (left/none/right), vertical/jump, attack, spell, dash/block (multi-discrete), rather than 13 macros; action space grows combinatorially but supports precise combos; or two-stage policy.
- **Action repeat / macro duration**: action holds for 1/2/4/8 steps; fewer decisions; can improve exploration and throughput at cost of precision. Implement action chunking with internal button toggles for edge-triggered attacks/jumps.
- **Edge-trigger helper actions**: actions that automatically release/press attack/jump across frames (e.g., `attack_once`) so policy doesn’t need alternate 4/0; avoids subtle timing failures.
- **Smart autojump / ledge traversal**: scripted low-level controller handles “go right” including jumping gaps and dropping ledges; policy selects high-level goals (room/door/enemy). Big simplification; risk of hiding failures/limiting skill.
- **Target selection actions**: action = choose target enemy/direction + attack; combine with observation nearest enemy.
- **Action masking**: mask `down+jump` unless standing on one-way ledge; mask attack unless ready; mask spell if mana/cooldown; mask dash if unavailable. Reduces invalid exploration.
- **Action penalties**: small cost for attack/spell spam/dash/jump to discourage mashing; risk hurting necessary actions; test.
- **Continuous actions** (analog movement, aim direction) + action heads; probably harder for platformer precision.
- **Learn press/release schedule**: include button state in obs or use Markov action where 4=attack currently holds; check actual InputMap edge behavior; expose justPressed vs held cleanly.
- **Check action 12 (down+jump) actually works**: newly added; verify on a known drop-through platform; ensure input order/jump edge; maybe requires pressing down first/jump same frame; test action semantics.
- **Gamepad/keyboard macro** — emulate exact human combos (e.g., attack, wait 2 frames, attack combo); timing matters.

---

## 6. C# / game engine / bridge optimizations

### Reset / simulation speed

- **In-place episode reset instead of full level rebuild** — Impact High, Effort Medium/Hard. `RLReset.StartFreshRun` currently disposes/recreates screens, builds full procedural layout, calls `GC.Collect`. For fixed seed, cache the level and reset mutable objects; save huge overhead especially in short episodes.
- **Cache generated level data/layout** — `LevelBuilder2` generation is deterministic per seed; cache `m_roomList`/room templates; clone/warm pool; skip `CreateLevel` if same seed.
- **Remove `GC.Collect()` on every reset** (or benchmark with/without) — it can cost milliseconds and stall; rely on GC/upstream pooling; tune `MONO_GC_PARAMS`.
- **Pool/reuse disposed objects/screens** — avoid reallocating 20k+ containers/sprites per reset; reuse room instances if fixed level.
- **Snapshot/restore game state** — memory-clone player/enemies/physics/projectile/drop/room fields for fast reset; harder with managed references; possible via serialization/custom state restore.
- **Fast restore via action replay?** — replay from seed is slower than snapshot; not helpful unless deterministic state copy.
- **Skip loading screens/music/content loads in AI mode** — already skipping screens/audio; audit for remaining expensive loads/texture reinitialization/audio setup.
- **Disable `RLRewardLog`/console/log files during training** unless requested; avoid file I/O/formatting per event.
- **Reduce level size / generate only needed rooms** — for early curriculum only first 2–5 rooms; major C# level builder change, not trivial; could build smaller level for early training and validate on full levels later.
- **Skip non-essential rooms initialization** until entered (lazy room enemy/object initialization) — if level detects rooms lazily in normal game? check; maybe already all initialized. Lazy loading rooms could cut reset time.
- **Run multiple episodes in one level without resetting geometry** — same as in-place reset; also avoids content disposal.
- **Avoid `Dispose`/rebuild of FNA render targets in no-render mode** — Phase 5 had FNA deferred disposal flush workaround; a true headless/no-GPU mode avoids this entirely.

### Engine / runtime optimizations

- **Build Release instead of Debug** — Impact Medium, Effort Easy. Benchmark; may improve Mono JIT code substantially.
- **Enable Mono LLVM/AOT compilation** (`mono --aot`, `MONO_ENV_OPTIONS=--llvm` if available) — tries native code generation for C#; AOT'ed binaries may start/simulate faster; test compatibility with FNA/Mono.
- **Port game to modern .NET (6/8/9)** — far faster runtime/JIT/GC than net40 Mono; huge engineering, FNA compatibility, plugin/content; likely biggest long-term game-speed unlock.
- **Use NativeAOT for game** — maybe smaller/faster but FNA compatibility/reflection challenges; current project has NativeAOT workflow upstream; huge effort.
- **Optimize hot game loop code** — profile Mono CPU (`perf`, sampling profiler); optimize physics collision broadphase, per-frame allocations, LINQ, string formatting, sprite/bounds calculations; avoid `UpdateCollisionBoxes`/`CalculateBounds` when unchanged; precompute.
- **Spatial hash for PhysicsManager collisions** — if collision checks O(n²) per room; measure; physics/level active room objects maybe dozens; optimize broadphase.
- **Skip visual-only systems in AI mode** — particles, rain/weather, text popups, outlines, shadows, background parallax, HUD updates, effect pools, textures; ensure logic unaffected; large code audit.
- **Disable audio already; verify no audio thread/device init overhead**.
- **Skip `Tween.Update`/logic for inactive rooms** — likely already room-only, verify.
- **Manual animation update cost** — `RLAdvanceAnimation` walks active room/player/projectiles/items/fx every frame; limit to gameplay-logic-dependent sprites/enemies, skip purely decorative animations; cache list; test speed.
- **Disable `Console.WriteLine` spam** — turret errors and reset logs; `Console.Error` overhead can be large under Mono/terminal; set `Console.SetOut(TextWriter.Null)` or guard logs with AI mode.
- **Reduce reset/step garbage allocations** — observation builder uses static buffers; check `RLObservation` loops/LINQ? uses arrays; string builder good; avoid per-step `new` in hot code; inspect Game loop for per-frame allocations.
- **Use `StringBuilder` static/reused** in `RLBridge.BuildObservation` rather than allocating each step; `StringBuilder` capacity currently constructor 1792 each step — reuse/reset; minor but free.
- **Optimize `RLEvents`** — trivial vs game; use arrays; no reflection.
- **Avoid `GC.Collect` in loop; tune Mono GC/sgen**; `MONO_GC_PARAMS=max-heap-size=... nursery-size=...`; test throughput.
- **Run game process pinned to dedicated cores / set nice/ionice**; use `taskset`/cgroups to isolate Mono workers from Python/Torch.
- **Disable CPU frequency scaling / set performance governor** — Ryzen; CachyOS CPU scheduler tuning; `cpupower frequency-set -g performance`; check C-states; modest.
- **Disable SMT or test SMT off** — sometimes reduces jitter; measure.
- **Increase process priority** — `nice -n -10`, `chrt`; careful.
- **Run each game under separate `numactl`/NUMA node** — single socket desktop, little benefit.
- **Compile native C# / remove debug symbols** — Release; disable debugger attach; `MONO_ENV_OPTIONS`.
- **Check Debug-only assertions/logging in FNA/DS2DEngine**; strip in Release; avoid `Console.WriteLine` in DS2DEngine/Garbage.

### Bridge / protocol optimizations

- **Use binary protocol instead of JSON** — Send fixed packed float32 array + small header (`struct.pack`/`np.frombuffer`) rather than JSON string/parse per step. High potential for Python CPU reduction; keep JSON for tests/tools/debug mode.
- **Avoid per-step JSON serialization of float strings** — `AppendFloat`/`ToString("R")` for 133 floats (~63 chars ×133 ~ 2KB/step? actually each ~10 chars => 1.3KB) at 1000 steps/s; reduce to float32 binary.
- **Shared memory ring buffer / mmap** — game writes obs/reward arrays into shared memory; Python reads numpy view directly; actions write to shared memory/int32; eliminates TCP/socket/json overhead and copies.
- **Unix domain sockets instead of TCP localhost** — simpler/faster IPC on Linux; minor vs JSON but easy.
- **`stdin`/`stdout` pipes instead of TCP** — avoid network stack; but blocking/buffering tricky; Unix socket/pipes.
- **TCP_NODELAY already set**; check `NoDelay` client and server; increase socket buffers; avoid `StreamReader/StreamWriter` UTF8 overhead if binary.
- **Send observations only when needed / compressed** — e.g., quantize floats to int16, delta encode, compress repetitive zeros; reduce JSON parse; binary packing makes this trivial.
- **Send reward breakdown only in debug mode** — currently JSON includes breakdown dict every step; for training we only need total reward; move breakdown behind env flag or separate logging/pull; reduces string building/parsing.
- **Avoid `info` copying / dict construction** in Python `RogueLegacyEnv._info`, `RewardModeWrapper`, VecMonitor; optional lightweight mode.
- **Zero-copy / numpy frombuffer** in C#/Python shared memory.
- **Move policy inference into C# (TorchSharp/ONNX Runtime)** for rollout generation: eliminate Python per-step inference/socket; C# computes network forward and stores transitions; Python trains batches periodically (e.g., every N steps). Big architectural speedup for environment stepping; complex training integration.
- **Native C++/Rust game bridge worker** with C++ RL loop or libtorch; Python only receives batches; Rust implementation of PPO? Massive effort.
- **Batch protocol for no-op/warmup** — for `reset`/intro skip, internals already send STEPs individually; implement a C# `RESET` option that auto-skips guided intro steps inside C# without Python round trips. Saves 190 Python turns per episode; also avoids hidden guide logic in Python. Big for reset speed.
- **`CLOSE`/startup handshake** — ensure fast process teardown; process launch overhead (~1–2s) mostly once per training; for many short runs, keep worker pool.
- **Eliminate Python `SubprocVecEnv` per-step pipe pickling** — SubprocVecEnv sends actions/obs through multiprocessing pipes/cloudpickle; custom C# or shared-memory worker could avoid; possibly significant at 1000 steps/s.
- **Batch actions across multiple game instances inside one C# process** — FNA/Graphics is global/singleton; process-level isolation currently; headless physics-only mode could potentially host multiple `Game` logic instances in one process/thread with separate worlds (very large rewrite; risky due statics `Game.*`, `ScreenManager`, `InputMap` static overrides, `Tween`, `SoundManager`, physics static helpers). Might be possible by running game logic without FNA/statics for each instance; crazy but huge potential.
- **Use `--no-watch` game flags to skip all FNA drawing** — already `RL_NO_RENDER=1`, but game still creates windows/Vulkan device. Add headless/SDL dummy driver/offscreen surface to avoid X11/Vulkan present overhead and free GPU/CPU; check FNA platform support.
- **Hide/close no-render windows** — avoids compositor overhead and user black screens; use X11 unmap/minimize or SDL hidden window flag in FNA; RogueLegacyEnv can launch under `xvfb-run` if available (not installed here; check; Xvfb may not be installed), or a virtual display per background env.
- **Disable FNA texture uploads/draws** — `RL_NO_RENDER` suppresses Draw already; ensure no hidden GPU work during Update (animations currently manual; no draws). Vulkan present in Reset still flushes disposal; could remove by avoiding render targets in no-render mode.
- **Suppress `Game.Draw` entirely** — already no-render returns; keep SuppressDraw; ensure FNA doesn't present.
- **Frame skip tuning in C#** — `RL_FRAME_SKIP=4`; test 2/4/8/12. Higher reduces Python steps/obs serialization/training sample count per wall-time; lower may improve control. Could adapt skip per curriculum.
- **Skip rendering watched env at high frame skip** — watch env default render every frame is slower; could render every 2nd/4th frame while still stepping fast (`RL_RENDER_EVERY`), or throttle Draw to 30fps using wall clock; still visible and nearly training-speed. Big for user watching.
- **Allow watch after training separately rather than rendering during training** — use `--no-watch` training, `evaluate.py` after; current default watch slows training 2x.
- **Game speed time scaling / deterministic update** — already fixed 1/60; can't speed game logic per update without changing semantics; could skip `Update` for idle frames? no.
- **Avoid `Thread.Sleep`/pacing in `RL_REAL_TIME`** — only used eval/watch; training off.
- **Disable GC/allocations from `Console.WriteLine` and string interpolation in hot loops** — profile.
- **Use unsafe/fast float formatting or binary int bits** in bridge.
- **Keep text/ledger logging off during training** — `RL_REWARD_LOG` env should not be set; ensure not inherited to training envs; unset it in `RogueLegacyEnv._launch` maybe currently inherits; if user has it set, every game logs to same file! Could strip `RL_REWARD_LOG` in training env or route per-env. Check: `env = os.environ.copy()`; if user exports RL_REWARD_LOG, training game processes inherit and lock/append same file -> contention/corruption! Optimization/robustness: remove or isolate in env launch unless explicit. (No code changed now.)

---

## 7. Python environment / vectorization optimizations

- **Profile `RogueLegacyEnv.step` Python overhead** — currently `_request` encodes line, `json.loads`, `_make_obs` creates `np.asarray` and checks `np.isfinite` over 133 values, `_info` copies dict, `RewardModeWrapper` copies info again, VecMonitor wraps; at 1000+ steps/s this adds up. Remove `np.isfinite` per step in fast mode, use binary arrays, skip info copy.
- **Avoid `json.loads` per step** — binary/shared memory; else use faster JSON parser (`orjson`/`ujson` maybe wheel) or simple split parsing since known format; careful.
- **Avoid `json.dumps` per step** — binary.
- **Reuse buffers** — preallocate obs `np.ndarray`, avoid list→array conversions; use `np.frombuffer` on binary.
- **Use `RewardModeWrapper` only for combat mode** — default full wrapper still adds one Python call/copy per step; inline reward mode into env or skip wrapper when full.
- **Disable `VecMonitor` / reduce logging** — VecMonitor computes episode info every step; small but test; TensorBoard logging overhead each rollout; can use custom minimal monitor.
- **Use a faster VecEnv** — SB3 `SubprocVecEnv` multiprocessing pipes pickling obs/action arrays; custom C++/Rust vector env, or batch socket interface; maybe `AsyncVectorEnv`? SB3 PPO expects sync VecEnv; custom shared-memory VecEnv could cut overhead.
- **Fewer Python-level wrappers** — `VecMonitor`, RewardModeWrapper, Gymnasium Env validation, etc.; direct loop for inference/eval; for PPO need VecEnv API but can strip validation.
- **PyTorch CPU tuning** — `torch.set_num_threads(1/2/4)`; default currently 6 threads (observed `torch.get_num_threads()==6`), may contend with 4+ game processes; test 1/2/4; set `OMP_NUM_THREADS`, `MKL_NUM_THREADS`; PyTorch may launch thread pools not needed for tiny MLP.
- **Run PPO in a separate process from env workers?** Already main process; CPU contention with game processes; pin main process to a different core than game workers (e.g., game workers cores 0–5, Python/Torch on core 6/7?) Ryzen 6 physical cores; taskset partition may help.
- **Use `torch.compile` / TorchScript** on policy — tiny MLP; overhead/compilation may not pay off; test inference/update time. `torch.compile` might speed fused MLP only if large.
- **Export policy to ONNX / C# / C++ for rollout inference** — avoid Python/PyTorch forward overhead per environment step; batch inference in C++ or C# (TorchSharp/ONNXRuntime) could speed; evaluate first whether Python inference is actual bottleneck (likely envs/game dominates).
- **Use JAX/Metal/ROCm for larger models** — if policy grows or becomes transformer/CNN, benchmark JAX/Torch GPU; not for tiny MLP.
- **Eliminate GUI callback cost in training** — `--no-imgui`; DearPyGui manual render 20fps plus Python updates; measure fps difference; maybe only update GUI every .1s or in separate process/thread (DearPyGui not thread-safe).
- **TensorBoard flush frequency** — lower writes/frequency; disable in speed runs.
- **Checkpoint frequency** — save less often; model small but disk/IO sync; best-model saving every rollout when improving can write many times; throttle.
- **Use `fork` instead of `forkserver` for worker startup** — faster startup for short runs; SB3 default forkserver; fork may be unsafe with threads/OpenGL but each worker creates Mono subprocess; Python worker fork faster; test.
- **Avoid launching/destroying Python SubprocVecEnv repeatedly** — persistent workers across runs; overkill.
- **Remove `py_compile`/extra scripts** — irrelevant.
- **Use `rl/.venv` with `uv` and precompiled wheels** — startup only; already.
- **Parallelize evaluation across envs** — evaluate deterministic episodes sequentially currently; use multiple env processes/eval workers; speeds hyperparameter/checkpoint selection (not training throughput).
- **Vectorize random/eval loops or use `torch.inference_mode`/`no_grad`** — `model.predict` uses no_grad likely; in custom loop use `torch.inference_mode()`; batch multiple env observations for inference; SB3 PPO already batches during training; evaluation one-by-one; batch eval for speed.
- **Use `numpy`/Torch tensor conversion efficiently** — avoid creating tensor per obs in custom inference; `model.policy.obs_to_tensor` batches.
- **Async envs / overlap observation transfer with game update** — pipeline game steps of env A with Python processing env B; `SubprocVecEnv.step_wait` already waits all workers together (sync barrier: slowest env governs); asynchronous actors could improve throughput if variance in reset/step times; PPO on-policy needs sync batch; use multiple enqueued steps with async vector env + rollout collector; potential moderate speedup.
- **Batch resets asynchronously** — resets during episode end could happen in background while other envs continue? PPO sync VecEnv `step` auto-resets workers in parallel; reset one env while others step; sync wait suffers tail latency. Separate reset worker/queue can reduce sync stalls; complexity.
- **Lower overhead of `VecMonitor` episode logging** — tried above.
- **Set `torch.inference_mode` for distribution sampling** — policy forward in PPO already no_grad.

---

## 8. Hardware / OS / parallelism / GPU ideas

- **Use 6–8 envs (not 4)** — easiest utilization boost; benchmark 1/2/4/6/8/10/12; measure throughput and tail latency; `n_envs` > physical cores may hurt.
- **Use fewer threads per PyTorch process** (see above) to avoid oversubscription with 6–8 Mono+SDL workers.
- **CPU governor `performance` / disable C6 sleep states** — minor, avoids frequency ramp.
- **Process affinity / core pinning** — `taskset -c` per game worker; keep Python/Torch on separate cores; avoid migration.
- **`nice`/`ionice`/realtime scheduling** — lower latency jitter (not raw throughput likely).
- **Disable SMT if jitter hurts game lockstep** — test; usually 6C/12T helps 8 envs.
- **Increase RAM/no swap** — already 30GB; ensure no swap pressure; each env ~350MB; 8 envs ~3GB fine; `vm.swappiness`.
- **Use tmpfs for logs/checkpoints** — only if I/O bottleneck; probably not.
- **GPU rendering contention** — no-render avoids game GPU drawing; load is CPU; keep GPU free for model; ROCm benchmark showed no speedup.
- **Use ROCm GPU only for larger nets/CNN/Transformer** — tested CPU vs GPU MLP: same wall time; SB3 warns GPU poor for MlpPolicy; GPU useful if model/vision becomes big.
- **Multi-GPU / distributed training** — not useful until model compute is bottleneck; distributed envs dominate.
- **Cluster / multiple machines** — run Ray RLlib/IMPALA/APPO actors on many machines/containers; scaling linearly with game-process CPU; high effort; could get 10–100× env throughput with hardware.
- **Cloud CPUs vs local** — per-step game processes CPU-bound; more cores better; GPU cloud irrelevant until model large.
- **Overclock CPU / PBO / RAM tuning** — small/moderate gain for emulator/game; verify stability/thermals.
- **Use CachyOS/performance kernel scheduler** — already CachyOS; try `sched_ext`/different governor; measure.
- **Avoid running TensorBoard/browser/GUI/other focused windows during training** — browser/TensorBoard uses CPU/GPU; closing windows recovers resources.
- **Watch mode display compositor overhead** — `--no-watch`; if watching, maybe run with low rendering load or `RL_FRAME_SKIP` high / external compositor off.
- **More RAM/cores?** — 6 cores/12 threads is the ceiling; 8 envs max sensible; upgrading CPU (16+ cores) linearly scales env throughput; dual-socket? overkill.
- **Use Windows/WSL?** — FNA/Mono performance might differ; Linux likely good; test.
- **Use a different Mono runtime / .NET AOT** — see engine section; biggest runtime-level gain.
- **Disable GPU compositor/desktop effects** — minor.
- **Measure power/thermal throttling** — check CPU clocks under sustained 4-env training; PBO/thermal limits may reduce throughput; improve cooling.

---

## 9. Big architectural / rewrite ideas (high risk, high ceiling)

- **Move game logic to a headless native simulator** — strip FNA/SDL/Vulkan/graphics/audio from Rogue Legacy; compile core game logic (C#/.NET 8 or port to C++/Rust) as a pure headless simulator. Enormous effort and compatibility risk, but could give 10–100× speed and multiple envs in one process.
- **In-process RL engine** — host policy inference inside the C# game process (TorchSharp/ONNX Runtime) and write transitions to shared memory/ring buffer; Python trainer only PPO updates. Removes per-step Python↔TCP roundtrip; likely 20–40% speedup at least if protocol overhead significant; big integration.
- **Shared-memory IPC** — C# producer writes binary obs/reward, Python consumer reads ring buffer; actions sent via shared int array/futex/event; eliminates JSON + socket parsing; medium/hard.
- **Custom C++/Rust vectorized env implementation** — faster IPC, zero-copy, direct PPO rollout collection; likely worthwhile only after game-side bottleneck addressed.
- **Parallelize within one game process** — multiple logical worlds/rooms in threads with no rendering: FNA/DS2DEngine statics make this very hard; could host `Game` logic headless with separate instances if all static state isolated; crazy/huge payoff.
- **Save-state / snapshot restore** — instant reset, branch rollouts for MCTS/planning; managed C# object graph makes snapshot hard; could serialize logical state (player/enemies/physics/room/drop/timers) manually; large but feasible; saves reset cost and enables tree search.
- **Lazy room initialization / partial level loading** — generate/init only current/neighbor rooms instead of all 118; requires reworking LevelBuilder/room object model; saves reset/initialization cost; matches normal game likely loads all rooms into lists though.
- **Custom training level / arena** — build a lightweight room with a dummy/enemy, ledges, target doors to teach basics; then transfer to full game. Could be in C# / separate simulator; huge for curriculum.
- **World model / neural simulator** — learn a fast approximate model of Rogue Legacy from logged transitions, train policies inside it, validate/fine-tune on real game; could unlock massive sample throughput if accurate; high research risk.
- **Human-demonstration dataset + offline RL** — record player sessions/scripts; train policy offline/BC first; avoids millions of live steps; need data collection/processing pipeline.
- **Privileged training/teacher distillation** — expert scripted bot with full game state/A* pathing plays; record state-action; distill into 133-obs policy; strong potential; requires game-state introspection and scripted controller.
- **Cheat/modded training state** — expose all room/enemy state to policy (more than obs), later distill; or temporarily disable traps/enemies/health loss for curriculum; changes game; label as modified training only.
- **Reward-model / human-feedback training** — periodic human preferences; expensive; not near-term.

---

## 10. Crazy / stupid / impossible ideas (entertainment section)

- **Run 1,000,000 parallel game instances** — impossible on this machine; CPU/RAM/window limits; even 100 would context-switch and slow everything.
- **Use the GPU to run the whole game simulation** — Rogue Legacy logic is CPU C#; GPU currently only renders; porting whole game to compute shaders is insane; tiny MLP doesn’t need GPU.
- **Train on GPU and CPU simultaneously for 2×** — yes technically run two models/processes, but both compete for CPU game envs; GPU only helps if model compute is bottleneck, which it isn’t.
- **Quantum RL / neuromorphic chip / analog computer** — not practical/available; no.
- **Infinite reward loophole intentionally** — e.g., reward `-inf` backtracking or unbounded loop farm; breaks PPO (NaN/inf) and teaches degenerate behavior; use finite penalties/clipping.
- **Teleport player directly to goal / skip game** — gives fast “training” on a different task; not Rogue Legacy; could be used only as a curriculum shortcut/behavior-cloning target.
- **Time travel / save-scumming in real game** — save-state snapshot could approximate; literal rewind unavailable.
- **Play the game at 1000× speed by setting gameTime huge** — fixed 1/60 updates; increasing step size breaks collision/tunneling; reducing delta across updates preserves logic; speed is CPU bound, not time-delta bound.
- **Delete physics/collision or enemies to make it fast** — speed yes, skill transfer no; only early curriculum maybe.
- **One-shot LLM prompt: “play Rogue Legacy”** — API latency/cost/hallucination, no real-time frame input; possible high-level planner with scripted low-level controller but not practical for fine control.
- **Random action search / infinite monkeys** — random baseline already gets stuck/death; probability of clearing rooms astronomically low.
- **Just keep adding negative penalties until it behaves** — will produce more standing/idling/early-death exploits; needs balanced shaping and evaluation.
- **Skip evaluation and trust training reward** — reward hacking; will select stuck/loop policies.
- **Only train on seed 0 and claim it's good** — overfits one layout; evaluate on held-out seeds.
- **Make every new room give infinite reward** — PPO values explode; room rushing/looping; finite unique-room rewards.
- **Reward time alive infinitely** — agent finds corners/ledges and never progresses; survival must pair with progress/combat.
- **Use `-100` backtrack penalty as terminal without thinking** — huge value scale can destabilize; test vs terminal event / reward clipping.
- **Train for 1B steps with current bugs** — burning days of compute on a reward-hacked policy; fix/test reward and eval loop first.
- **Hard-code every room layout or human walkthrough macros** — brittle/non-general; useful only as scripted demonstrations/teacher.
- **Have the model memorize seed 0 exactly (policy table by state)** — overfit; maybe diagnostic upper bound; won’t generalize.
- **Replace game with a text adventure/simplified game** — loses platformer challenge; could still be a useful curriculum toy.
- **Send screenshots to a VLM** — rendering + VLM latency huge; maybe offline analysis of failure clips, not real-time control.
- **Ask the game itself to reveal optimal actions (cheat engine/AI director)** — maybe hidden AI in editor; unlikely; introspection of level graph/A* is more practical.
- **Reward the agent for pressing buttons quickly / entropy farming** — disastrous exploit; don’t.
- **Make reward always positive so returns look nice** — PPO optimizes whatever maximizing; likely loops/farm; evaluate raw outcomes.
- **Make every episode 5000 steps to “get more data”** — more steps per episode but lots of idle steps; need success-weighted sampling/eval; episode length alone not good.
- **Use browser/Electron UI for progress bar** — fun, but overhead; ImGui already lighter.
- **Run game on GPU via Vulkan compute for game logic** — effectively porting entire engine; absurd.
- **Have one game process handle multiple agents/actions simultaneously** — input state single player; would need time-multiplexing between runs in one process, loses parallelism; only useful if two worlds in separate threads (statics prevent).
- **Use filesystem/network as reward channel** — current RLRewardLog works for manual; not for speed; avoid per-event disk writes in training.
- **Use `RL_REWARD_LOG` in all training envs sharing one file** — file contention/corruption/performance; only enable debug for one env.
- **Render all envs for “visual debugging”** — 4× rendering cost; watch one max; no-render rest.
- **Keep all windows visible/focused to avoid pause** — we added PauseGame guard; rendering still costs; background windows can remain hidden.
- **Use a single giant neural network with world model + policy + value + reward model** — cool research project; much harder to train/stabilize.
- **Global reward normalization across envs with extreme penalties** — maybe better but can distort; test.
- **Train during gameplay manually in parallel** — user input conflicts with RL processes/CPU; separate machine/cores; don’t fight for focus.
- **Use `xvfb-run` for every env** — if Xvfb installed, hides windows but adds X server overhead; better native headless/SDL hidden window; currently xvfb-run not installed.
- **Set window invisible/minimized in FNA** — could reduce compositor overhead/black screens; requires FNA/SDL flags, unsure APIs; crazy/easy-ish.
- **Overclock to 10GHz / freeze CPU** — not possible; don’t freeze.

---

## 11. Concrete experiment queue (ordered by likely ROI)

1. **Benchmark with `--no-watch --no-imgui --n-envs 6/8`** and `--device cpu`, `n_steps=512/1024`, log fps and wall time.
2. **Profile reset vs step vs PPO update** with timing instrumentation (temporary, not necessarily committed).
3. **Try Release build + Mono AOT/LLVM** and benchmark game step throughput.
4. **Suppress console logs and remove per-reset `GC.Collect` / pooling**; measure reset time.
5. **Implement fast in-place reset / level cache** for fixed seed; measure new episodes/sec.
6. **Strip reward breakdown from JSON/replace with binary** or shared-memory; measure Python CPU before/after.
7. **Tune PPO hyperparams/reward scale** (normalize observations/rewards, lower `-100`, cap room_loop, maybe entropy bonus) on short runs; evaluate deterministic on 5 seeds.
8. **Build scripted/BC warm start** (right+attack/jump guide, room progression) and distill into PPO.
9. **Action masking / reduced action set early curriculum**; add macro/edge-trigger helpers.
10. **Observation upgrades** (one-way ledges, hazard/enemy state, loop counters, frame stack) paired with proper eval.
11. **If still bottlenecked:** headless game / .NET port / in-process inference / shared-memory / custom vector env.
12. **Only if model becomes huge:** revisit ROCm GPU; current MLP doesn’t benefit.

---

## 12. Anti-optimizations (things that look good but hurt)

- Rendering all envs or watching while training.
- Training on one seed and evaluating on the same seed only.
- Increasing `frame_skip` without testing control quality; high skip may look faster per second but learn slower or degenerate.
- Stacking large negative penalties (`-100`, `-10`) without normalization; PPO value loss explodes or learns to die/stall/loop to escape.
- Adding reward terms for every partial behavior without checking reward breakdown/exploits; produces new reward hacks.
- Assuming GPU always helps RL; this task is CPU/game-process bound.
- Assuming more envs always helps past CPU saturation; oversubscription increases wall time.
- Resuming from poisoned checkpoints after reward changes; old model’s learned values/exploits persist.
- Logging every component/event to files during high-throughput training.
- Using `--watch-realtime` for training; it intentionally caps to 60 updates/s.
- Keeping ImGui updates at full FPS on every env step; our callback throttles to 20 Hz, but `--no-imgui` is fastest.
- Changing reward weights silently; keep `REWARDS.md` and tests in sync.
