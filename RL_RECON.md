# Phase 1 Recon — Rogue Legacy 1 (FNA / C#)

Read-only reconnaissance for Phase 1 of `plan.md`. No game source was changed; this file is the only new document. Line numbers refer to the current `rl-env` branch.

## 1. Project / framework / language version

| Project | File | TargetFramework | Notes |
|---|---|---|---|
| RogueCastle (game) | `RogueCastle/RogueCastle.csproj:5` | `net40` | `AssemblyName` = `RogueLegacy` (`:9`) |
| DS2DEngine | `DS2DEngine/DS2DEngine.csproj:5` | `net40` | engine physics/render/game objects |
| InputSystem | `InputSystem/InputSystem.csproj:5` | `net40` | input snapshots and `InputMap` |
| SpriteSystem | `SpriteSystem/SpriteSystem.csproj:5` | `net40` | |
| Tweener | `Tweener/Tweener.csproj:5` | `net40` | |
| RogueLegacy.Core (separate) | `RogueLegacy.Core.csproj:5` | `net8.0` | not part of the `net40` game build |

- All projects use SDK-style `Microsoft.NET.Sdk`. No `<LangVersion>` is set anywhere (verified by grep). Treat the game projects as `net40` / conservative C#: no `async/await`, no `System.Text.Json`, no netstandard/netcore APIs.
- No explicit `<Compile Include=...>` entries exist; SDK default globbing includes new `.cs` files under the project directory automatically (confirmed by the already-committed `RogueCastle/src/RL/RLStartup.cs` compiling). New files in `RogueCastle/src/RL/` will be picked up without csproj edits.

## 2. Main game class, update/draw, clock

- `RogueCastle/src/Game.cs:24`: `public class Game : Microsoft.Xna.Framework.Game`; constructor at `:83`.
- Timing setup in constructor:
  - `this.IsFixedTimeStep = false;` at `:129`
  - `this.graphics.SynchronizeWithVerticalRetrace = !LevelEV.SHOW_FPS;` at `:130`
  - `TargetElapsedTime` is commented out at `:132`
  - `m_frameLimit = 1 / 40f;` at `:74`, with two pre-built forced `GameTime` objects at `:237-238`.
- `Update(GameTime gameTime)` override at `RogueCastle/src/Game.cs:636`:
  - startup screen selection (title/tutorial/castle etc.) at `:686-823`; `RLStartup.StartCastleRun()` hook is at `:782-786`.
  - `TotalGameTime = (float)gameTime.TotalGameTime.TotalSeconds;` at `:826` (static global used widely for animations).
  - elapsed-time clamp/swap: if `gameTime.ElapsedGameTime.TotalSeconds > m_frameLimit` (`:829`), it swaps between the two forced 1/40 s `GameTime` values (`:828-841`).
  - update order: `SoundManager.Update(gameTimeToUse)` `:850`, `InputManager.Update(gameTimeToUse)` `:852`, debug input `:853-854`, `Tween.Update(gameTimeToUse)` `:855`, `ScreenManager.Update(gameTimeToUse)` `:856`, `SoundManager.Update3DSounds()` `:857`, `base.Update(gameTime)` `:858`.
- `Draw(GameTime gameTime)` override at `Game.cs:929`: calls `ScreenManager.Draw(gameTime)` `:932` and `base.Draw(gameTime)` `:933`.
- `GameTime.ElapsedGameTime` / `TotalGameTime` usage is spread across gameplay (`RogueCastle/src`: 96 occurrences; `DS2DEngine/src`: 11). Examples include `PlayerObj.Update` (`PlayerObj.cs:1252`), `EnemyObj.Update` (`EnemyObj.cs:256`), room updates, projectile updates, animations, and `Game.TotalGameTime`-based room decorations. Phase 4 determinism must account for both the `GameTime` passed down from `Game.Update`/`Draw` and the static `Game.TotalGameTime`.

## 3. Input handling

### Low-level input
- `InputSystem/InputManager.cs`:
  - `Update(GameTime)` at `:107` snapshots keyboard/gamepad/mouse/touch state once per frame.
  - Keyboard held: `Pressed(Keys, PlayerIndex)` `:245` (`IsKeyDown`).
  - Gamepad held: `Pressed(Buttons, PlayerIndex)` `:250`.
  - Edge detection: `JustPressed(Keys, ...)` `:288`/`:313` (`IsKeyDown && previous IsKeyUp`), `JustPressed(Buttons, ...)` `:337`/`:376`, `PreviousStatePressed(Buttons)` `:266`, joystick `JustPressed` `:408`/`Pressed` `:446`.
- `InputSystem/InputMap.cs`:
  - `JustPressed(int id)` at `:79` and `Pressed(int id)` at `:124` are the main “is logical action X edge/held this frame?” methods. They check gamepad/joystick mappings then keyboard mappings; mouse sentinels `F13/F14/F15` map to extra logical actions (`:110-118`, `:154-162`). `LockKeyboardInput` at `:20`.
  - `Game.GlobalInput` (`Game.cs:64`) is a static `InputMap` created with `new InputMap(PlayerIndex.One, true)` in `InitializeGlobalInput()` (`Game.cs:293-367`). Keyboard defaults: Jump `S`/`Space`, Spell `W`, Attack `D`, Block `A`, DashLeft `Q`, DashRight `E`, Up `I`/`Up`, Down `K`/`Down`, Left `J`/`Left`, Right `L`/`Right` (`:310-324`); menu bindings at `:301-308`; `MENU_CONFIRM3/MENU_CANCEL3` use `F13/F14` (`:361-362`).

### Logical action IDs (`RogueCastle/src/Types/InputMapType.cs:11-45`)
- Menu: `MENU_CONFIRM1=0`, `MENU_CONFIRM2=1`, `MENU_CANCEL1=2`, `MENU_CANCEL2=3`, `MENU_OPTIONS=4`, `MENU_ROGUEMODE=5`, `MENU_CREDITS=6`, `MENU_PROFILECARD=7`, `MENU_PAUSE=8`, `MENU_MAP=9`.
- Player: `PLAYER_JUMP1=10`, `PLAYER_JUMP2=11`, `PLAYER_ATTACK=12`, `PLAYER_BLOCK=13`, `PLAYER_DASHLEFT=14`, `PLAYER_DASHRIGHT=15`, `PLAYER_UP1=16`, `PLAYER_UP2=17`, `PLAYER_DOWN1=18`, `PLAYER_DOWN2=19`, `PLAYER_LEFT1=20`, `PLAYER_LEFT2=21`, `PLAYER_RIGHT1=22`, `PLAYER_RIGHT2=23`, `PLAYER_SPELL1=24`.
- Other: `MENU_PROFILESELECT=25`, `MENU_DELETEPROFILE=26`, `MENU_CONFIRM3=27`, `MENU_CANCEL3=28`, `Total=29`.

### Where actions are read in gameplay
- `PlayerObj.HandleInput()` `RogueCastle/src/Game Objects/Player/PlayerObj.cs:573` → `InputControls()` `:737-1229`.
  - Block: `Pressed/JustPressed(PLAYER_BLOCK)` `:758-778`.
  - Left/right (and facing): `Pressed(PLAYER_LEFT1/LEFT2/RIGHT1/RIGHT2)` `:798-843`; sets `HeadingX` ±1 (`:807`, `:814`) and `Flip` (`:823`, `:825`).
  - Jump / double jump: `JustPressed(PLAYER_JUMP1/JUMP2)` ground `:849`, air `:881`; jump velocities set at `:852` (`-JumpHeight`) and `:884` (`-DoubleJumpHeight`). Jump height/gravity release uses held checks (`:1404`).
  - Air down-attack: `JustPressed(PLAYER_DOWN1/DOWN2)` `:928-939`.
  - Ground/air attack: `JustPressed(PLAYER_ATTACK)` `:940-988` (held down modifies air attack at `:945`).
  - Spell/class abilities: `:992-1106` (`JustPressed(PLAYER_SPELL1)` at `:1004`, block interactions at `:1011`, etc.).
  - Dash: `JustPressed(PLAYER_DASHLEFT)` `:1113`, `JustPressed(PLAYER_DASHRIGHT)` `:1142`; sets `HeadingX` ±1 (`:1123`, `:1155`) and `CurrentSpeed = DashSpeed`.
  - Flying movement: `Pressed(PLAYER_UP*/DOWN*)` plus direct gamepad checks `InputManager.Pressed(Buttons.LeftThumbstickUp/Down, PlayerIndex.One)` at `:1180`/`:1182`.
- `ProceduralLevelScreen.HandleInput()` `RogueCastle/src/Screens/ProceduralLevelScreen.cs:1656`: pause via `MENU_PAUSE` `:1658`, then calls `m_player.HandleInput()` `:1664-1665` when not killed.
- Other direct `InputManager.Pressed/JustPressed` checks exist outside `InputMap` (grep: 467 total input call matches in `RogueCastle/src`, including `PlayerObj.HandleDebugInput` `:672`/`:675`, menus, options). Those must also be considered if full input interception is needed in Phase 3.

## 4. Screen / state system

- `RogueCastle/src/Screens/Base Objects/RCScreenManager.cs`: central screen manager (`DisplayScreen` `:242-359`; `LoadScreen` `:400-431`; `Update` `:464-478`; `Draw` `:480+`).
- `RCScreenManager.LoadPlayer()` `:232-240` creates the persistent `PlayerObj` at `(200, 200)` and calls `m_player.Initialize()`.
- `DisplayScreen(int screenType, bool pauseOtherScreens, List<object> objList)` routes screens:
  - `Title`, `TitleWhite`, `StartingRoom`, `Lineage`, etc. load via `LoadScreen(...)` `:266-274`.
  - `Level` at `:276-281`: creates/loads a level unless warping within an existing level.
  - `GameOver` `:285-288`, `Skill` `:282-284`, and menu/dialog screens are added on top with `AddScreen`.
- `LoadScreen` `:400-431` creates a `LoadingScreen` (`:424`) and adds it; `LoadingScreen` asynchronously builds the real screen in `BeginLoading()` (`RogueCastle/src/Screens/LoadingScreen.cs:151`):
  - `ScreenType.Title`/`TitleWhite` → `new TitleScreen()` `:196-203`.
  - `ScreenType.Lineage` → `new LineageScreen()` `:204-210`.
  - `ScreenType.Level` / `Ending` / `StartingRoom` / `TutorialRoom` → build a `ProceduralLevelScreen` via `LevelBuilder2` (`:211-275`).
  - For `Level` when spawning a fresh map: `RLStartup.ApplyLevelSeed()` then `LevelBuilder2.CreateLevel(...)` `:253-255`.
- **Active gameplay screen in the castle:** `ProceduralLevelScreen` (`ScreenType.Level`). Its `Update` (`ProceduralLevelScreen.cs:1496-1619`) updates room, player, projectile manager, physics manager, room transitions, and camera; its `HandleInput` (`:1656-1668`) calls player input. `RoomObj` instances live inside `ProceduralLevelScreen.RoomList` and `CurrentRoom` is managed there.

## 5. Player (`RogueCastle/src/Game Objects/Player/PlayerObj.cs`)

- Class: `public class PlayerObj : CharacterObj, IDealsDamageObj` at `:14`.
- Position / velocity / geometry (inherited):
  - `Position` from `DS2DEngine/src/GameObjs/GameObj.cs:240`; `X` `:188`, `Y` `:215`; `Bounds` `:417`, `AbsBounds` `:454`.
  - `CurrentSpeed` from `GameObj.cs:39`.
  - `HeadingX`/`HeadingY`/`Heading` `GameObj.cs:376/382/388`.
  - `AccelerationX`/`AccelerationY` from `DS2DEngine/src/GameObjs/PhysicsObj.cs:338`/`:344`; enabled flags `:33-34`.
  - `PlayerObj.Bounds` override returns `TerrainBounds` at `PlayerObj.cs:3706-3714`.
- Health / mana:
  - `BaseHealth` `:65`; `BaseMana` `:46`.
  - `CharacterObj.CurrentHealth` clamps 0..MaxHealth (`RogueCastle/src/Game Objects/CharacterObj.cs:48-60`).
  - `CurrentMana` `:47-59`; `MaxMana` `:3631-3662`; `MaxHealth` `:3664-3695`.
  - `Initialize()` sets full health/mana at `:387-404`.
- Ground flag: `m_isTouchingGround` and `IsTouchingGround` in `CharacterObj.cs:31`, `:137`.
- Facing: `Flip` override at `PlayerObj.cs:4278-4297`; heading via `HeadingX`.
- Damage taken: `HitPlayer(GameObj obj)` `PlayerObj.cs:2252-2441`. Damage calculation and application is `:2295-2304` (`CurrentHealth -= damage`). Death branches at `:2369-2400`:
  - `SpecialItem == Revive` → restore 25% max health `:2371-2378`.
  - `Death_Dodge` skill chance → restore 10% `:2381-2388`.
  - Inside challenge boss room → `challengeRoom.KickPlayerOut()` `:2391-2395`.
  - Otherwise → `AttachedLevel.SetObjectKilledPlayer(obj); Kill();` `:2398-2399`.
- `Kill(bool giveXP = true)` `:2449-2468`: sets `Game.PlayerStats.IsDead = true` `:2463`, `m_isKilled = true` `:2465`, calls `AttachedLevel.RunGameOver()` `:2466`.
- `Reset()` `:2514-2542` resets player state and `Position = Vector2.One` `:2532`; `ResetLevels()` `:2544-2550` refills health/mana.
- `CharacterObj` base (`RogueCastle/src/Game Objects/CharacterObj.cs`): shared health, `m_isKilled` `:33`, `Kill(bool)` `:92-104`, `Reset()` `:106-124`, `IsKilled` `:136`.

## 6. Enemies (`RogueCastle/src/Game Objects/EnemyObjs/EnemyObj.cs`)

- Abstract class: `public abstract class EnemyObj : CharacterObj, IDealsDamageObj` at `:13`.
- Position/velocity/bounds: inherited from `GameObj`/`PhysicsObj` as above; enemy ground state from `CharacterObj`.
- Data fields: `m_damage` `:28`, `Type` (byte) `:104`, `Difficulty` `:85`, `Level` `:41-50`, `m_target` (`PlayerObj`) `:84`, `IsDemented` `:38`.
- Health: inherited `CharacterObj.CurrentHealth` (`CharacterObj.cs:48-60`).
- Damage taken: `HitEnemy(int damage, Vector2 collisionPt, bool isPlayer)` `:808-873`; health reduced at `:821` / `:828`; knockback and last-hit tracking at `:844-871`.
- Death: death check in `Update` at `:393-394` (`CurrentHealth <= 0 && IsKilled == false && m_bossVersionKilled == false` → `Kill()`); `Kill(bool giveXP = true)` `:881+` calls `m_levelScreen.KillEnemy(this)` `:905` and handles drops/sounds; `KillSilently()` `:876-879`.
- Reset: `Reset()` `:1092-1111`; room-transition state reset `ResetState()` `:1113+`; `CheckGroundCollision()` `:458-558`.
- Enemy damage to player: enemy/projectile collisions reach `PlayerObj.HitPlayer` (called from `PlayerObj.cs:2099` and several enemy subclasses, e.g. `EnemyObj_Fireball.cs:563`, `EnemyObj_LastBoss.cs:1720`, `EnemyObj_Eyeball.cs:749`).

## 7. Projectiles (`RogueCastle/src/Game Objects/ProjectileObj.cs`)

- Class: `public class ProjectileObj : PhysicsObj, IDealsDamageObj` at `:13`.
- Fields/properties: `:15-47` (including `Damage`, `LifeSpan`, `IsAlive`, `CollidesWithTerrain`, `DestroysWithTerrain`, `DestroysWithEnemy`, `Target`, `Spell`, `Source`, `DestroyOnRoomTransition`, `IsDying`, `WrapProjectile`).
- Constructor `:49-58`: sets `CollisionTypeTag = GameTypes.CollisionType_ENEMY`, `CollidesWithTerrain = true`, `DestroysWithEnemy = true`, `DestroyOnRoomTransition = true`.
- Lifecycle: `Reset()` `:60-93`; `UpdateHeading()` `:95-105`; `Update(GameTime)` `:107-266`; lifetime expiry sets `IsAlive = false` at `:254-256`.
- Collision: `CollisionResponse(...)` `:288-376` handles terrain (`:298-361`) and non-terrain (`:363-375`); `RunDestroyAnimation(bool hitPlayer)` `:458+`; `KillProjectile()` `:603-607` sets `IsAlive = false; IsDying = false;`; `Dispose()` `:609-619`.
- Damage to the player happens through generic physics collision: `PlayerObj.cs:2099` calls `HitPlayer(otherBox.AbsParent)`. Projectile-to-enemy/player damage is driven by the projectile manager and `HitEnemy`/`HitPlayer` collisions.

## 8. Rooms, terrain, room transitions

- `RogueCastle/src/Screens/ProceduralLevelScreen.cs`:
  - `m_currentRoom` field `:39`; `CurrentRoom` property `:3277`.
  - `LoadPhysicsObjects(RoomObj room)` `:495-542`: clears physics manager `:499`, adds terrain `:501-502`, projectiles `:504-505`, game objects `:507-517`, doors `:520-521`, enemies `:523-536`, temp enemies `:538-539`, player `:541`.
  - `CheckForRoomTransition()` `:1190-1448`: loops rooms `:1194`; detects player inside another room's bounds via `roomObj.Bounds.Contains((int)m_player.X, (int)m_player.Y)` `:1198`; resets room enemies/state `:1201-1212`; `m_player.RoomTransitionReset()` `:1213`; saves `:1217-1218`; old room `OnExit()` `:1355-1356`; sets `m_currentRoom = roomObj` `:1358`; records enemy start positions `:1396-1401`; destroys projectiles/loads new physics/destroys drops `:1403-1407`; calls new room `OnEnter()` `:1441-1442`.
  - `Update` `:1496-1619`: updates `CurrentRoom` `:1536`, `m_player` `:1538-1539`, projectile manager `:1544`, physics manager `:1545`; checks room transition only when player leaves camera bounds `:1548-1549`; updates camera `:1551-1552`.
  - `RunGameOver()` `:2495-2532` gathers killed enemies/data and shows `ScreenType.GameOver` via tween at `:2531`.
  - `ItemDropCollected(int)` `:2842-2863`; `KillEnemy(EnemyObj)` `:2830-2840`.
- `RogueCastle/src/Game Objects/RoomObjs/RoomObj.cs`:
  - `LevelType` `:21`, `Level` `:22`, `DoorList` `:23`, `EnemyList` `:24`, `TerrainObjList` `:25`, `GameObjList` `:26`, `BorderList` `:27`, `TempEnemyList` `:28`, `IsReversed` `:31`, `LinkedRoom` `:39`, `Player` `:53`.
  - `OnEnter()` `:100-131`, `OnExit()` `:133-145`.
- Terrain:
  - `RogueCastle/src/Game Objects/TerrainObj.cs:12`: `TerrainObj : BlankObj`; sets `CollisionTypeTag = GameTypes.CollisionType_WALL` at `:19`; collision flags inherited from `PhysicsObj` (`CollidesLeft/Right/Top/Bottom` at `DS2DEngine/src/GameObjs/PhysicsObj.cs:19-22`).
  - `RogueCastle/src/Game Objects/DoorObj.cs:10`: `DoorObj : TerrainObj`, stores owning `Room` `:14`, `CollisionResponse` `:44`.
  - `PhysicsObj.UpdatePhysics(GameTime)` `PhysicsObj.cs:99-111` integrates acceleration by `elapsedSeconds`; `PhysicsObj.CollisionResponse` `:209-252` resolves terrain MTD using the `Collides*` flags.
- Room membership during gameplay is a full `ProceduralLevelScreen`: the player moves within the current room's physics; crossing into another room's rectangle triggers `CheckForRoomTransition` and swaps active physics/enemies/projectiles for that room.

## 9. New game / new heir flow and death reset

### Starting a new game (normal menus)
1. `TitleScreen.OnEnter()` (`RogueCastle/src/Screens/TitleScreen.cs:208`): resets menu flags `:220-224`, calls `LoadSaveData()` `:255`.
2. `TitleScreen.LoadSaveData()` `:292-302`: `SkillSystem.ResetAllTraits()`, disposes/recreates `Game.PlayerStats = new PlayerStats()`, resets player (`Player.Reset()`), calls `SaveManager.LoadFiles(..., PlayerData, Lineage, UpgradeData)`.
3. `TitleScreen.OnEnter()` sets `m_startNewLegacy = !Game.PlayerStats.CharacterFound` `:258`, `m_heroIsDead = Game.PlayerStats.IsDead` `:259`, `m_startNewGamePlus = Game.PlayerStats.LastbossBeaten` `:260`, `m_loadStartingRoom = Game.PlayerStats.LoadStartingRoom` `:261`.
4. Menu confirm: `TitleScreen.HandleInput()` `:400-406` detects `MENU_CONFIRM*` and calls `StartPressed()` `:345`.
5. `StartPressed()`:
   - If no active legacy (`m_startNewLegacy == true`): marks `Game.PlayerStats.CharacterFound = true` `:363`; optionally resets new-game-plus flags `:365-378`; sets `Gold = 0` `:380`; randomizes head piece `:384`; clears `EnemiesKilledInRun` `:385`; saves `PlayerData, Lineage, UpgradeData` `:387`; shows `ScreenType.StartingRoom` `:388`.
   - If continuing: if `m_heroIsDead` shows `ScreenType.Lineage` `:359`; else if `m_loadStartingRoom` shows `StartingRoom` `:354`; else `Level` `:356`.
6. `StartingRoomObj` (`RogueCastle/src/Game Objects/RoomObjs/StartingRoomObj.cs`):
   - On entering: clears `HasArchitectFee` if no map `:247-248`, sets `TutorialComplete = true` `:250`, sets `IsDead = false` `:251`, refills `Player.CurrentHealth/Mana`, sets `Player.ForceInvincible = false` `:254-256`, saves `:257`, resets `m_playerWalkedOut` `:274`.
   - Leaving left side transitions to `Skill` screen `:352-358`; leaving right side sets `m_playerWalkedOut` and calls `LoadLevel()` `:360-363` → `Game.ScreenManager.DisplayScreen(ScreenType.Level, true, null)` `:473-476`.
7. `LineageScreen` (when selecting an heir after death):
   - `OnEnter()` `RogueCastle/src/Screens/LineageScreen.cs:331` loads/reconstructs lineage rows.
   - Confirm in `HandleInput()` `:699-715`: sets `Game.PlayerStats.IsFemale`, opens `LineageChoiceWarning` dialogue, sets confirm handler to `StartGame` `:712`, cancel handler `CancelSelection` `:714`.
   - `StartGame()` `:867-914`: copies selected lineage into `Game.PlayerStats` (head/shoulder/chest pieces, gender, class, traits, spell, name, age, child age, roman numeral) `:871-882`, clears `HasProsopagnosia` `:882`, sets wizard spell list when Wizard `:885-906`, clears `CurrentBranches` `:909`, then `DisplayScreen(ScreenType.StartingRoom, true)` `:913`.

### Death / new-heir state reset
- Death entry: `PlayerObj.Kill()` sets `Game.PlayerStats.IsDead = true` `:2463`, `m_isKilled = true` `:2465`, calls `AttachedLevel.RunGameOver()` `:2466` → `ProceduralLevelScreen.RunGameOver()` `:2495` → `DisplayScreen(ScreenType.GameOver, true, dataList)` `:2531`.
- `GameOverScreen.OnEnter()` (`RogueCastle/src/Screens/GameOverScreen.cs:134-205`) performs the persisted post-death mutation:
  - records a new `FamilyTreeNode` from current stats and adds to `FamilyTreeArray` `:149-167`;
  - clears `CurrentBranches` `:168-169`;
  - sets `IsDead = true` `:172`;
  - resets `Traits = Vector2.Zero`, `NewBossBeaten`, `RerolledChildren`, `HasArchitectFee`, `NumEnemiesBeaten`, `LichHealth`, `LichMana`, `LichHealthMod` `:173-180`;
  - increments `TimesDead` `:181`; sets `LoadStartingRoom = true` `:182`; clears `EnemiesKilledInRun` `:183`;
  - clears `SpecialItem` except entrance/token items `:185-191`; preserves `HasProsopagnosia` if prior trait `:193-195`; saves `PlayerData, Lineage, MapData` `:197` and backup all `:198`;
  - restores stored traits for the death animation `:200-201`.
- `GameOverScreen.HandleInput()` `:437-465`: confirm/cancel advances animation then on final confirm `DisplayScreen(ScreenType.Title, true, null)` `:459`.
- Returning to `TitleScreen` calls `LoadSaveData()` again (`TitleScreen.cs:255`, `:292-302`), resetting traits/PlayerStats/player to saved death state, then the dead flag routes title confirm to `Lineage` (`TitleScreen.cs:258-261`, `:358-359`).
- New heir selection rebuilds `Game.PlayerStats` fields from `LineageScreen.StartGame()` and re-enters `StartingRoom` (`StartingRoomObj.OnEnter` resets `IsDead=false`, full health/mana, position, etc.).

### RNG / determinism notes
- `RogueCastle/src/RL/RLStartup.cs` parses `--seed`, `--random-seed`, `--start-castle` `:15-77`; setting `--start-castle` sets `LevelEV.DISABLE_SAVING = true` `:68`; `ApplyLevelSeed()` calls `CDGMath.SetSeed(Seed)` `:84-90`; `StartCastleRun()` builds a fresh Knight/Dagger `PlayerStats` and starts `ScreenType.Level` `:147-178`.
- `CDGMath.SetSeed` seeds the shared `Random` in `DS2DEngine/src/CDGMath.cs:16`. There is also a one-off `new Random()` in `CDGMath.cs:136` and `RLStartup.cs:52`; any Phase 4/5 determinism work should verify whether any gameplay path bypasses `CDGMath` randomness.

## 10. Gold and player death locations

- Gold stored at `Game.PlayerStats.Gold` (`RogueCastle/src/Game Objects/Player/PlayerStats.cs:14`).
- Gold awarded in `ItemDropObj.GiveReward(PlayerObj player, TextManager textManager)` (`RogueCastle/src/Game Objects/ItemDropObj.cs:89-147`):
  - Coin/Diamond/BigDiamond/MoneyBag cases `:93-97`: calls `player.AttachedLevel.ItemDropCollected(DropType)` `:97`.
  - amount calculation `:99-102`; `Game.PlayerStats.Gold += goldAmount;` at `:103`; floating text at `:104`.
  - pickup call site: `PlayerObj.cs:2109-2112` (item drop collision check; `itemDrop.IsCollectable`, `GiveReward` at `:2112`).
- Gold deduction: toll collector in `StartingRoomObj.cs:649-650` (`Gold -= (int)goldLost`).
- `ItemDropCollected` reward bookkeeping at `ProceduralLevelScreen.cs:2842-2863`.
- Player death: see section 5/9. Key lines: damage/death branch `PlayerObj.cs:2369-2400`; `PlayerObj.Kill` `:2449-2468`; `AttachedLevel.RunGameOver()` `:2466` → `ProceduralLevelScreen.cs:2495-2532` → `GameOverScreen.cs:134-205` (sets `IsDead = true` at `:172`, `TimesDead++` at `:181`, `LoadStartingRoom=true` at `:182`).

## Build and run verification

Build command (from repo root):

```bash
dotnet build -c Debug /mnt/developmentSSD/projects/RogueLegacy1/RogueLegacy.sln
```

Result: **Build succeeded**, 0 errors, 1 pre-existing warning (`RogueCastle/LocaleBuilder.cs(24,31): warning CS0414`, unused `SPACE_SEPARATOR`). Output `RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe` produced.

Run command:

```bash
timeout 12 mono RogueCastle/bin/x64/Debug/net40/RogueLegacy.exe --seed 12345 --start-castle
```

Result: process stayed alive until `timeout` killed it (exit code 124, expected). Captured console output (trimmed):

```text
[RL] Level seed: 12345
[RL] Starting directly in the castle (saving disabled).
Controller 0: DualSense Wireless Controller, GUID: ..., Mapping: ...
Validation layers enabled, expect debug level performance!
SDL_GPU Driver: Vulkan
Vulkan Device: AMD Radeon RX 7900 XTX (RADV NAVI31)
Vulkan Driver: radv Mesa 26.3.2-arch3.2
Vulkan Conformance: 1.4.5.3
Loading Config file
This should only be used for debug purposes
[RL] Applying level seed: 12345
Created sequential area of size: 24
Created sequential area of size: 26
////////// ALL SEQUENTIAL AREAS SUCCESSFULLY ADDED
Created non-sequential area of size: 27
Created non-sequential area of size: 23
////////// ALL NON-SEQUENTIAL AREAS SUCCESSFULLY ADDED
////////// LEVEL CREATION SUCCESSFUL
[RL] Level layout: 115 rooms, hash D72DF534
ERROR: Turret set with delay of 0. Shoots too fast.   (repeated, pre-existing room/asset warning)
Disposing Loading Screen
Disposing Impact Effect Pool
```

Observed: deterministic layout log matches earlier runs (seed `12345` → 115 rooms, hash `D72DF534`; earlier seed `54321` → 119 rooms, hash `A4AAE404`). The game renders and stays responsive when launched with `RLStartup`; `DISPLAY=:0` was already available (fallback headless wrapper: `xvfb-run -a`).

## Open questions / items to watch in later phases

1. **Phase 5 reset strategy:** normal death persists through `GameOverScreen.OnEnter` (save calls at `GameOverScreen.cs:197-198`) and `TitleScreen.LoadSaveData()` (save load at `TitleScreen.cs:298`). For `RESET <seed>` we need to decide whether to bypass these screens and directly rebuild `PlayerStats`/`Player`/`ProceduralLevelScreen`, and ensure `SaveManager.LoadFiles`/`SaveFiles` side effects don't corrupt state when `DISABLE_SAVING` is set. `DISABLE_SAVING` only guards saving (`SaveGameManager.cs:117`, `:153`, `:181`), not loading.
2. **Deterministic timing:** all `GameTime.ElapsedGameTime` consumers plus static `Game.TotalGameTime` (`Game.cs:826`) and the 1/40 s frame-limit clamp (`Game.cs:829-841`) must be controlled in AI mode; `RogueCastle/src` has ~96 elapsed/total time references.
3. **Direct input checks:** besides `Game.GlobalInput` (`InputMap`), direct `InputManager` checks exist in `PlayerObj` (`:672`, `:675`, `:1180`, `:1182`) and menu/debug paths; Phase 3 should intercept both if the RL action must fully own input.
4. **Input/state edge cases:** `PlayerObj.InputControls` uses both `JustPressed` and `Pressed`, and jump/gravity release reads held jump state (`:1404`); Phase 3/4 must preserve one-frame edge semantics across `RL_FRAME_SKIP`.
5. **Menu/tutorial traps:** `StartingRoomObj.OnEnter` forces `TutorialComplete = true` (`:250`), but dialogue/skill/item screens can still be pushed via `DisplayScreen`; AI mode needs to avoid or auto-dismiss them. `TitleScreen`/`LineageScreen`/`GameOverScreen` are ordinary screens in `RCScreenManager` and can be skipped by direct `ScreenType.Level` entry as demonstrated by `RLStartup.StartCastleRun()`.
6. **Existing `RLStartup` behavior is intentionally active without `RL_AI`:** `--seed`/`--start-castle` are CLI-only launcher options (committed earlier); Phase 2+ must leave these working as-is while gating new RL bridge behavior behind `RL_AI=1`.
