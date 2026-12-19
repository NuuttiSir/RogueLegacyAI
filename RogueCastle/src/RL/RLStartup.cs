using System;
using System.Globalization;
using DS2DEngine;
using Microsoft.Xna.Framework;
using SDL3;

namespace RogueCastle
{
    public static class RLStartup
    {
        public static bool HasSeed { get; private set; }
        public static int Seed { get; private set; }
        public static bool StartCastle { get; private set; }
        public static bool HasOptions { get { return HasSeed || StartCastle; } }

        public static bool TryParse(string[] args)
        {
            HasSeed = false;
            Seed = 0;
            StartCastle = false;

            if (args == null)
                return true;

            for (int i = 0; i < args.Length; i++)
            {
                string arg = args[i];
                if (arg == "--seed")
                {
                    int seed;
                    if (i + 1 >= args.Length || !TryParseSeed(args[i + 1], out seed))
                    {
                        Console.Error.WriteLine("Invalid --seed. Usage: --seed <int>");
                        return false;
                    }
                    HasSeed = true;
                    Seed = seed;
                    i++;
                }
                else if (arg.StartsWith("--seed=", StringComparison.Ordinal))
                {
                    int seed;
                    if (!TryParseSeed(arg.Substring("--seed=".Length), out seed))
                    {
                        Console.Error.WriteLine("Invalid --seed. Usage: --seed=<int>");
                        return false;
                    }
                    HasSeed = true;
                    Seed = seed;
                }
                else if (arg == "--random-seed")
                {
                    Seed = new Random().Next();
                    HasSeed = true;
                }
                else if (arg == "--start-castle")
                {
                    StartCastle = true;
                }
            }

            if (StartCastle)
            {
                // Applied after Program's retail overrides so the CLI mode wins.
                LevelEV.LOAD_SPLASH_SCREEN = false;
                LevelEV.LOAD_TITLE_SCREEN = false;
                LevelEV.RUN_TESTROOM = false;
                LevelEV.RUN_TUTORIAL = false;
                LevelEV.DISABLE_SAVING = true;
            }

            if (HasSeed)
                Console.WriteLine("[RL] Level seed: " + Seed.ToString(CultureInfo.InvariantCulture));
            if (StartCastle)
                Console.WriteLine("[RL] Starting directly in the castle (saving disabled).");

            return true;
        }

        private static bool TryParseSeed(string value, out int seed)
        {
            return int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out seed);
        }

        public static bool TryGetEnvInt(string name, out int value)
        {
            value = 0;
            string raw = Environment.GetEnvironmentVariable(name);
            if (string.IsNullOrEmpty(raw))
                return false;
            return int.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
        }

        // RL: place rendered AI game windows at the requested screen coordinates.
        public static void ApplyWindowPlacement(Game game)
        {
            if (RLBridge.AIEnabled == false || game == null || game.Window == null)
                return;
            int x, y;
            if (TryGetEnvInt("RL_WINDOW_X", out x) == false ||
                TryGetEnvInt("RL_WINDOW_Y", out y) == false)
                return;
            try
            {
                SDL.SDL_SetWindowPosition(game.Window.Handle, x, y);
                Console.WriteLine("[RL] Window position: " +
                    x.ToString(CultureInfo.InvariantCulture) + "," +
                    y.ToString(CultureInfo.InvariantCulture));
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("[RL] Failed to set window position: " + ex.Message);
            }
        }

        public static void ApplyLevelSeed()
        {
            if (HasSeed == false)
                return;
            CDGMath.SetSeed(Seed);
            Console.WriteLine("[RL] Applying level seed: " + Seed.ToString(CultureInfo.InvariantCulture));
        }

        // RL: set and apply the seed for a synchronous RESET/fresh AI run.
        public static void ApplyRunSeed(int seed)
        {
            HasSeed = true;
            Seed = seed;
            CDGMath.SetSeed(seed);
            Console.WriteLine("[RL] Applying level seed: " + Seed.ToString(CultureInfo.InvariantCulture));
        }

        // RL: strip every enemy from the level when RL_ENEMIES=none. Static mode
        // keeps them in place and only skips their AI updates (see RoomObj.Update).
        public static void ApplyEnemyMode(ProceduralLevelScreen level)
        {
            if (level == null || level.RoomList == null || RLBridge.EnemyMode != RLEnemyMode.None)
                return;

            int removed = 0;
            foreach (RoomObj room in level.RoomList)
            {
                for (int i = room.EnemyList.Count - 1; i >= 0; i--)
                {
                    room.EnemyList[i].Dispose();
                    room.EnemyList.RemoveAt(i);
                    removed++;
                }
                for (int i = room.TempEnemyList.Count - 1; i >= 0; i--)
                {
                    room.TempEnemyList[i].Dispose();
                    room.TempEnemyList.RemoveAt(i);
                    removed++;
                }
            }
            Console.WriteLine("[RL] Enemies removed (RL_ENEMIES=none): " +
                removed.ToString(CultureInfo.InvariantCulture));
        }

        public static void LogLevelLayout(ProceduralLevelScreen level)
        {
            if (HasSeed == false || level == null || level.RoomList == null)
                return;

            unchecked
            {
                uint hash = 2166136261;
                foreach (RoomObj room in level.RoomList)
                {
                    HashString(ref hash, room.Name);
                    HashString(ref hash, room.Tag);
                    HashInt(ref hash, (int)room.LevelType);
                    HashInt(ref hash, (int)room.X);
                    HashInt(ref hash, (int)room.Y);
                    HashInt(ref hash, room.Width);
                    HashInt(ref hash, room.Height);
                    HashInt(ref hash, room.IsReversed ? 1 : 0);
                    HashInt(ref hash, room.EnemyList.Count);
                    HashInt(ref hash, room.TerrainObjList.Count);
                    HashInt(ref hash, room.GameObjList.Count);
                }

                Console.WriteLine("[RL] Level layout: " + level.RoomList.Count.ToString(CultureInfo.InvariantCulture) +
                    " rooms, hash " + hash.ToString("X8", CultureInfo.InvariantCulture));
            }
        }

        private static void HashString(ref uint hash, string value)
        {
            if (value == null)
            {
                HashInt(ref hash, -1);
                return;
            }
            HashInt(ref hash, value.Length);
            for (int i = 0; i < value.Length; i++)
                HashInt(ref hash, value[i]);
        }

        private static void HashInt(ref uint hash, int value)
        {
            unchecked
            {
                hash ^= (byte)(value & 0xff);
                hash *= 16777619;
                hash ^= (byte)((value >> 8) & 0xff);
                hash *= 16777619;
                hash ^= (byte)((value >> 16) & 0xff);
                hash *= 16777619;
                hash ^= (byte)((value >> 24) & 0xff);
                hash *= 16777619;
            }
        }

        public static void StartCastleRun()
        {
            // RL: AI mode uses the deterministic synchronous reset path.
            if (RLBridge.AIEnabled)
            {
                RLReset.StartFreshRun(RLReset.GetInitialSeed());
                return;
            }

            SkillSystem.ResetAllTraits();
            Game.PlayerStats.Dispose();
            Game.PlayerStats = new PlayerStats();
            Game.PlayerStats.PlayerName = "Lee";
            Game.PlayerStats.Class = ClassType.Knight;
            Game.PlayerStats.Spell = SpellType.Dagger;
            Game.PlayerStats.HeadPiece = 1;
            Game.PlayerStats.ShoulderPiece = 1;
            Game.PlayerStats.ChestPiece = 1;
            Game.PlayerStats.Traits = new Vector2(TraitType.None, TraitType.None);
            Game.PlayerStats.CurrentLevel = 0;
            Game.PlayerStats.Gold = 0;
            Game.PlayerStats.TutorialComplete = true;
            Game.PlayerStats.CharacterFound = true;
            Game.PlayerStats.LoadStartingRoom = true;
            Game.PlayerStats.IsDead = false;
            Game.PlayerStats.LockCastle = false;

            Game.ScreenManager.DisplayScreen(ScreenType.Level, true, null);

            // Reinitialize the player against the fresh stats and start at full health/mana.
            if (Game.ScreenManager.Player != null)
            {
                Game.ScreenManager.Player.Reset();
                Game.ScreenManager.Player.CurrentHealth = Game.ScreenManager.Player.MaxHealth;
                Game.ScreenManager.Player.CurrentMana = Game.ScreenManager.Player.MaxMana;
                Game.PlayerStats.CurrentHealth = Game.ScreenManager.Player.MaxHealth;
                Game.PlayerStats.CurrentMana = (int)Game.ScreenManager.Player.MaxMana;
            }
        }
    }
}
