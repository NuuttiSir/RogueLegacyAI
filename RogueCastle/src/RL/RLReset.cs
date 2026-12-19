using System;
using System.Globalization;
using DS2DEngine;
using Microsoft.Xna.Framework;
using Tweener;

namespace RogueCastle
{
    // RL: synchronous fresh-run reset used by AI startup and RESET <seed>.
    public static class RLReset
    {
        public static int GetInitialSeed()
        {
            if (RLStartup.HasSeed)
                return RLStartup.Seed;

            string raw = Environment.GetEnvironmentVariable("RL_SEED");
            if (string.IsNullOrEmpty(raw) == false)
            {
                int envSeed;
                if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out envSeed))
                    return envSeed;
                Console.Error.WriteLine("[RL] Invalid RL_SEED '" + raw + "'; using 0.");
            }
            return 0;
        }

        public static void StartFreshRun(int seed)
        {
            RCScreenManager manager = Game.ScreenManager;
            if (manager == null)
                return;
            Game game = manager.Game as Game;
            if (game == null)
                return;

            // RL: start a fresh reward/termination episode.
            RLEvents.ResetEpisode();

            // Stop old tweens and clear physics references before disposing the old level.
            Tween.StopAll(false);
            if (game.PhysicsManager != null)
                game.PhysicsManager.RemoveAllObjects();
            manager.RLPrepareForReset();
            manager.RLResetScreens();
            // Reclaim disposed old-run objects before building the next run.
            GC.Collect();

            // Fixed fresh Knight/Dagger run stats.
            SkillSystem.ResetAllTraits();
            Game.PlayerStats.Dispose();
            CDGMath.SetSeed(seed);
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
            Game.PlayerStats.TimesDead = 0;
            Game.PlayerStats.EnemiesKilledInRun.Clear();
            Game.HoursPlayedSinceLastSave = 0;

            // Reset the persistent player against the new stats.
            PlayerObj player = manager.Player;
            if (player != null)
            {
                player.AttachLevel(null);
                player.ResetForRLRun();
                player.CurrentHealth = player.MaxHealth;
                player.CurrentMana = player.MaxMana;
                Game.PlayerStats.CurrentHealth = player.MaxHealth;
                Game.PlayerStats.CurrentMana = (int)player.MaxMana;
            }

            // Seed again immediately before level construction so layout depends only on the seed.
            RLStartup.ApplyRunSeed(seed);
            game.RLResetClock();

            ProceduralLevelScreen level = LevelBuilder2.CreateLevel(null, Game.Area1List);
            RLStartup.ApplyEnemyMode(level);
            RLStartup.LogLevelLayout(level);

            if (player != null)
            {
                level.Player = player;
                player.AttachLevel(level);
            }
            for (int i = 0; i < level.RoomList.Count; i++)
                level.RoomList[i].RoomNumber = i + 1;

            manager.AttachMap(level);
            manager.LoadingComplete(ScreenType.Level);
            manager.AddScreen(level, PlayerIndex.One);

            // RL: flush FNA3D deferred resource disposals that no-render mode would otherwise skip.
            if (RLBridge.NoRender && game.GraphicsDevice != null)
            {
                game.GraphicsDevice.SetRenderTarget(null);
                game.GraphicsDevice.Present();
            }

            Console.WriteLine("[RL] Fresh run ready with seed " + seed.ToString(CultureInfo.InvariantCulture) +
                " (" + level.RoomList.Count.ToString(CultureInfo.InvariantCulture) + " rooms).");
        }
    }
}
