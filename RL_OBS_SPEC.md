# RL Observation Specification (Phase 6)

Version: 1  
Bridge field: `obs` (JSON array of floats)  
Fixed length: **133**  
Reference implementation: `RogueCastle/src/RL/RLObservation.cs`

## General rules

- `obs` is a flat JSON array. Every element is a finite number, formatted with `CultureInfo.InvariantCulture`.
- All features are normalized to roughly `[-1, 1]` (specific ranges below). Values are clipped/documented per field.
- Index layout is fixed and contiguous. Length is:
  - player: `12`
  - 5 enemy slots × 4 features = `20`
  - 5 projectile slots × 4 features = `20`
  - terrain grid: `11 × 7 = 77`
  - 4 door slots = `4`
  - total: `12 + 20 + 20 + 77 + 4 = 133`
- Python consumers **must read the observation length from the first `RESET` response** (`len(message["obs"])`) and build their `Box` observation space from that length rather than hard-coding `133` in two places. If a future spec adds/remove features, update this document and `RLObservation.cs`; Python picks up the new length from `RESET`.
- If the level/player is unavailable (e.g. during very early startup), the vector is all `0.0` and `done=false`.

## Player features — indices `0..11`

| Index | Name | Meaning / normalization |
|---:|---|---|
| 0 | `player_x` | Player X relative to current room bounds: `clamp(2 * (player.X - room.X) / room.Width - 1, -1, 1)`. `0` if no room. |
| 1 | `player_y` | Player Y relative to current room bounds: `clamp(2 * (player.Y - room.Y) / room.Height - 1, -1, 1)`. Screen Y increases downward, so top is `-1`, bottom is `+1`. |
| 2 | `player_vx` | Horizontal velocity estimate `(Heading.X * CurrentSpeed + AccelerationX) / 1000`, clipped `[-1, 1]`. |
| 3 | `player_vy` | Vertical velocity estimate `AccelerationY / 1000`, clipped `[-1, 1]`. Screen Y: negative is upward/jumping. |
| 4 | `hp_fraction` | `CurrentHealth / MaxHealth`, clipped `[0, 1]`. |
| 5 | `mp_fraction` | `CurrentMana / MaxMana`, clipped `[0, 1]`. |
| 6 | `on_ground` | `1` if `IsTouchingGround`, else `0`. |
| 7 | `facing` | `-1` if `Flip == SpriteEffects.FlipHorizontally` (left), `+1` otherwise (right). |
| 8 | `attack_ready` | `1` if `IsAttackReady` (not killed, no active logic set, not blocking/tanooki, not Dragon), else `0`. |
| 9 | `spell_ready` | `1` if `IsSpellReady` (not killed and spell/rapid-spell cooldowns are `<= 0`), else `0`. |
| 10 | `dash_ready` | `1` if `IsDashReady` (not killed, dash cooldown `<= 0`, `CanAirDash`, not blocking/tanooki, and grounded or air-dash charges remain), else `0`. |
| 11 | `block_ready` | `1` if `IsBlockReady` (not killed, `CanBlock`, not tanooki, no active logic set), else `0`. |

`IsAttackReady`, `IsSpellReady`, `IsDashReady`, and `IsBlockReady` are read-only properties added to `PlayerObj.cs` marked `// RL:`.

## Nearest enemies — 5 slots, indices `12..31`

Each slot is 4 floats, slot `i` starts at `12 + 4*i` (i = 0..4):

| Offset | Name | Meaning / normalization |
|---:|---|---|
| +0 | `dx` | `clamp((enemy.X - player.X) / 1320, -1, 1)` |
| +1 | `dy` | `clamp((enemy.Y - player.Y) / 1320, -1, 1)` |
| +2 | `hp_fraction` | `clamp(enemy.CurrentHealth / enemy.MaxHealth, 0, 1)` |
| +3 | `type_id` | `clamp(enemy.Type / 34, 0, 1)` where `34 = EnemyType.Total`. Real enemy types are `1..33`; `0` is padding/none. |

Selection and ordering:

- Candidates are live enemies in the current room from `room.EnemyList` followed by `room.TempEnemyList`, filtered to `!IsDisposed && !IsKilled && Visible && CurrentHealth > 0`.
- Sorted by squared distance `(enemy.X - player.X)^2 + (enemy.Y - player.Y)^2` from the player (nearest first). Equal distances keep room-list order.
- If fewer than 5 enemies exist, remaining slots are all `0.0` (zero-padded). Slot `0` is the nearest enemy.

## Nearest hostile projectiles — 5 slots, indices `32..51`

Each slot is 4 floats, slot `i` starts at `32 + 4*i` (i = 0..4):

| Offset | Name | Meaning / normalization |
|---:|---|---|
| +0 | `dx` | `clamp((projectile.X - player.X) / 1320, -1, 1)` |
| +1 | `dy` | `clamp((projectile.Y - player.Y) / 1320, -1, 1)` |
| +2 | `vx` | Velocity X estimate / `1200`, clipped `[-1, 1]`. |
| +3 | `vy` | Velocity Y estimate / `1200`, clipped `[-1, 1]`. |

Selection, velocity, and ordering:

- Candidates come from `level.ProjectileManager.ActiveProjectileList`, filtered to `!IsDisposed && IsAlive && !IsDying && Visible` and `CollisionTypeTag` in `{CollisionType_ENEMY, CollisionType_ENEMYWALL, CollisionType_GLOBAL_DAMAGE_WALL}` (i.e. projectiles that can hurt the player; player-owned projectiles are excluded).
- Sorted by squared distance from the player (nearest first).
- Velocity estimate: if `|AccelerationX| + |AccelerationY| >= 0.001`, use `(AccelerationX, AccelerationY)`; otherwise use `(HeadingX * CurrentSpeed, HeadingY * CurrentSpeed)`. This covers standard ballistic/chasing projectiles and heading-driven spells.
- If fewer than 5 projectiles exist, remaining slots are all `0.0`.

## Local terrain grid — indices `52..128`

- Shape: **7 rows × 11 columns = 77** values, row-major.
- Row `0` is topmost; row `6` is bottommost. Column `0` is leftmost; column `10` is rightmost.
- Index for `(row, col)`: `52 + row * 11 + col`.
- Tile size: **60 × 60 px**.
- Anchor: the tile containing the player, using floor division:
  - `anchor_col = floor(player.X / 60)`
  - `anchor_row = floor(player.Y / 60)`
- Cell `(row, col)` covers world rectangle:
  - `x = (anchor_col + col - 5) * 60`
  - `y = (anchor_row + row - 3) * 60`
  - `width = 60`, `height = 60`
- Value is `1.0` if the cell rectangle intersects the `Bounds` rectangle of any `TerrainObj` in `room.TerrainObjList` that is not disposed and has `IsCollidable == true`; otherwise `0.0`.
- `0.0 = empty/open`, `1.0 = solid`. Rotated terrain contributes its axis-aligned `Bounds` (conservative solid marking).

## Room doors / exits — indices `129..132`

Fixed 4-slot vector, ordered:

| Index | Side |
|---:|---|
| 129 | `left` |
| 130 | `right` |
| 131 | `top` |
| 132 | `bottom` |

- Side assignment uses `DoorObj.DoorPosition` (`"Left"`, `"Right"`, `"Top"`, `"Bottom"`).
- Special doors with another value (e.g. `"None"` boss doors) are assigned to the nearest room edge using the door center relative to the room center: horizontal side if `|dx / room.Width| >= |dy / room.Height|`, otherwise vertical side.
- For each side, find the nearest door center on that side. Door center is the center of `DoorObj.Bounds`.
- If a side has at least one door: `clamp(distance_from_player_to_door_center / 1320, 0, 1)`.
- If a side has no door: sentinel `-1.0`.

## Full index map

| Range | Count | Contents |
|---|---:|---|
| `0..11` | 12 | player features |
| `12..31` | 20 | 5 enemies × `[dx, dy, hp_fraction, type_id]` |
| `32..51` | 20 | 5 projectiles × `[dx, dy, vx, vy]` |
| `52..128` | 77 | 11×7 terrain grid (row-major, top-left to bottom-right) |
| `129..132` | 4 | door distances `[left, right, top, bottom]` |

Example validation in Python:

```python
msg = reset_response_json
obs = msg["obs"]
obs_len = len(obs)  # use this for gymnasium.spaces.Box(shape=(obs_len,))
assert all(isinstance(v, (int, float)) for v in obs)
```
