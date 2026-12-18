using System;
using DS2DEngine;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace RogueCastle
{
    // RL: fixed-length, normalized observation vector (see RL_OBS_SPEC.md).
    public static class RLObservation
    {
        public const int PlayerFeatures = 12;
        public const int EnemySlots = 5;
        public const int EnemyFeatures = 4;
        public const int ProjectileSlots = 5;
        public const int ProjectileFeatures = 4;
        public const int TerrainCols = 11;
        public const int TerrainRows = 7;
        public const int DoorSlots = 4;

        public const int EnemyOffset = PlayerFeatures;
        public const int ProjectileOffset = EnemyOffset + EnemySlots * EnemyFeatures;
        public const int TerrainOffset = ProjectileOffset + ProjectileSlots * ProjectileFeatures;
        public const int DoorOffset = TerrainOffset + TerrainCols * TerrainRows;
        public const int Length = DoorOffset + DoorSlots; // 133

        private const float TileSize = 60f;
        private const float RelativePositionScale = 1320f;
        private const float PlayerVelocityScale = 1000f;
        private const float ProjectileVelocityScale = 1200f;
        private const float RoomDistanceScale = 1320f;

        private static readonly EnemyObj[] s_enemySlots = new EnemyObj[EnemySlots];
        private static readonly float[] s_enemyDistances = new float[EnemySlots];
        private static readonly ProjectileObj[] s_projectileSlots = new ProjectileObj[ProjectileSlots];
        private static readonly float[] s_projectileDistances = new float[ProjectileSlots];
        private static readonly float[] s_doorDistances = new float[DoorSlots];

        public static void Fill(Game game, float[] values)
        {
            if (values == null || values.Length < Length)
                return;

            for (int i = 0; i < Length; i++)
                values[i] = 0f;

            if (game == null || Game.ScreenManager == null)
                return;

            ProceduralLevelScreen level = Game.ScreenManager.GetLevelScreen();
            PlayerObj player = Game.ScreenManager.Player;
            if (player == null && level != null)
                player = level.Player;
            if (player == null)
                return;

            RoomObj room = level != null ? level.CurrentRoom : null;
            FillPlayer(values, player, room);
            if (level == null || room == null)
                return;

            FillEnemies(values, player, room);
            FillProjectiles(values, player, level);
            FillTerrain(values, player, room);
            FillDoors(values, player, room);
        }

        private static void FillPlayer(float[] values, PlayerObj player, RoomObj room)
        {
            float roomWidth = room != null && room.Width > 0 ? room.Width : 1f;
            float roomHeight = room != null && room.Height > 0 ? room.Height : 1f;
            float roomX = room != null ? room.X : 0f;
            float roomY = room != null ? room.Y : 0f;

            if (room != null)
            {
                values[0] = Clamp((2f * (player.X - roomX) / roomWidth) - 1f, -1f, 1f);
                values[1] = Clamp((2f * (player.Y - roomY) / roomHeight) - 1f, -1f, 1f);
            }

            float vx = player.Heading.X * player.CurrentSpeed + player.AccelerationX;
            float vy = player.AccelerationY;
            values[2] = Clamp(vx / PlayerVelocityScale, -1f, 1f);
            values[3] = Clamp(vy / PlayerVelocityScale, -1f, 1f);

            float maxHealth = player.MaxHealth;
            float maxMana = player.MaxMana;
            values[4] = maxHealth > 0f ? Clamp(player.CurrentHealth / maxHealth, 0f, 1f) : 0f;
            values[5] = maxMana > 0f ? Clamp(player.CurrentMana / maxMana, 0f, 1f) : 0f;

            values[6] = player.IsTouchingGround ? 1f : 0f;
            values[7] = player.Flip == SpriteEffects.FlipHorizontally ? -1f : 1f;
            values[8] = player.IsAttackReady ? 1f : 0f;
            values[9] = player.IsSpellReady ? 1f : 0f;
            values[10] = player.IsDashReady ? 1f : 0f;
            values[11] = player.IsBlockReady ? 1f : 0f;
        }

        private static void FillEnemies(float[] values, PlayerObj player, RoomObj room)
        {
            for (int i = 0; i < EnemySlots; i++)
            {
                s_enemySlots[i] = null;
                s_enemyDistances[i] = float.MaxValue;
            }

            float playerX = player.X;
            float playerY = player.Y;
            InsertEnemies(room.EnemyList, playerX, playerY);
            InsertEnemies(room.TempEnemyList, playerX, playerY);

            for (int slot = 0; slot < EnemySlots; slot++)
            {
                EnemyObj enemy = s_enemySlots[slot];
                if (enemy == null)
                    continue;

                int index = EnemyOffset + slot * EnemyFeatures;
                values[index] = Clamp((enemy.X - playerX) / RelativePositionScale, -1f, 1f);
                values[index + 1] = Clamp((enemy.Y - playerY) / RelativePositionScale, -1f, 1f);
                float maxHealth = enemy.MaxHealth;
                values[index + 2] = maxHealth > 0f ? Clamp(enemy.CurrentHealth / (float)maxHealth, 0f, 1f) : 0f;
                values[index + 3] = Clamp(enemy.Type / (float)EnemyType.Total, 0f, 1f);
                s_enemySlots[slot] = null;
            }
        }

        private static void InsertEnemies(System.Collections.Generic.List<EnemyObj> enemies, float playerX, float playerY)
        {
            if (enemies == null)
                return;

            for (int i = 0; i < enemies.Count; i++)
            {
                EnemyObj enemy = enemies[i];
                if (enemy == null || enemy.IsDisposed || enemy.IsKilled || enemy.Visible == false || enemy.CurrentHealth <= 0)
                    continue;

                float dx = enemy.X - playerX;
                float dy = enemy.Y - playerY;
                float distance = dx * dx + dy * dy;
                for (int slot = 0; slot < EnemySlots; slot++)
                {
                    if (distance < s_enemyDistances[slot])
                    {
                        for (int shift = EnemySlots - 1; shift > slot; shift--)
                        {
                            s_enemySlots[shift] = s_enemySlots[shift - 1];
                            s_enemyDistances[shift] = s_enemyDistances[shift - 1];
                        }
                        s_enemySlots[slot] = enemy;
                        s_enemyDistances[slot] = distance;
                        break;
                    }
                }
            }
        }

        private static void FillProjectiles(float[] values, PlayerObj player, ProceduralLevelScreen level)
        {
            for (int i = 0; i < ProjectileSlots; i++)
            {
                s_projectileSlots[i] = null;
                s_projectileDistances[i] = float.MaxValue;
            }

            if (level.ProjectileManager != null && level.ProjectileManager.ActiveProjectileList != null)
            {
                System.Collections.Generic.List<ProjectileObj> projectiles = level.ProjectileManager.ActiveProjectileList;
                float playerX = player.X;
                float playerY = player.Y;

                for (int i = 0; i < projectiles.Count; i++)
                {
                    ProjectileObj projectile = projectiles[i];
                    if (projectile == null || projectile.IsDisposed || projectile.IsAlive == false || projectile.IsDying || projectile.Visible == false)
                        continue;

                    int tag = projectile.CollisionTypeTag;
                    if (tag != GameTypes.CollisionType_ENEMY && tag != GameTypes.CollisionType_ENEMYWALL && tag != GameTypes.CollisionType_GLOBAL_DAMAGE_WALL)
                        continue;

                    float dx = projectile.X - playerX;
                    float dy = projectile.Y - playerY;
                    float distance = dx * dx + dy * dy;
                    for (int slot = 0; slot < ProjectileSlots; slot++)
                    {
                        if (distance < s_projectileDistances[slot])
                        {
                            for (int shift = ProjectileSlots - 1; shift > slot; shift--)
                            {
                                s_projectileSlots[shift] = s_projectileSlots[shift - 1];
                                s_projectileDistances[shift] = s_projectileDistances[shift - 1];
                            }
                            s_projectileSlots[slot] = projectile;
                            s_projectileDistances[slot] = distance;
                            break;
                        }
                    }
                }
            }

            for (int slot = 0; slot < ProjectileSlots; slot++)
            {
                ProjectileObj projectile = s_projectileSlots[slot];
                if (projectile == null)
                    continue;

                int index = ProjectileOffset + slot * ProjectileFeatures;
                values[index] = Clamp((projectile.X - player.X) / RelativePositionScale, -1f, 1f);
                values[index + 1] = Clamp((projectile.Y - player.Y) / RelativePositionScale, -1f, 1f);

                float vx = projectile.AccelerationX;
                float vy = projectile.AccelerationY;
                if (Math.Abs(vx) + Math.Abs(vy) < 0.001f)
                {
                    vx = projectile.HeadingX * projectile.CurrentSpeed;
                    vy = projectile.HeadingY * projectile.CurrentSpeed;
                }
                values[index + 2] = Clamp(vx / ProjectileVelocityScale, -1f, 1f);
                values[index + 3] = Clamp(vy / ProjectileVelocityScale, -1f, 1f);
                s_projectileSlots[slot] = null;
            }
        }

        private static void FillTerrain(float[] values, PlayerObj player, RoomObj room)
        {
            if (room.TerrainObjList == null)
                return;

            int anchorCol = (int)Math.Floor(player.X / TileSize);
            int anchorRow = (int)Math.Floor(player.Y / TileSize);
            int halfCols = TerrainCols / 2;
            int halfRows = TerrainRows / 2;

            for (int row = 0; row < TerrainRows; row++)
            {
                int tileY = anchorRow + row - halfRows;
                for (int col = 0; col < TerrainCols; col++)
                {
                    int tileX = anchorCol + col - halfCols;
                    Rectangle cell = new Rectangle(
                        (int)(tileX * TileSize),
                        (int)(tileY * TileSize),
                        (int)TileSize,
                        (int)TileSize);

                    bool solid = false;
                    for (int i = 0; i < room.TerrainObjList.Count; i++)
                    {
                        TerrainObj terrain = room.TerrainObjList[i];
                        if (terrain == null || terrain.IsDisposed || terrain.IsCollidable == false)
                            continue;
                        if (CollisionMath.Intersects(terrain.Bounds, cell))
                        {
                            solid = true;
                            break;
                        }
                    }

                    values[TerrainOffset + row * TerrainCols + col] = solid ? 1f : 0f;
                }
            }
        }

        private static void FillDoors(float[] values, PlayerObj player, RoomObj room)
        {
            for (int side = 0; side < DoorSlots; side++)
                s_doorDistances[side] = float.MaxValue;

            if (room.DoorList != null)
            {
                for (int i = 0; i < room.DoorList.Count; i++)
                {
                    DoorObj door = room.DoorList[i];
                    if (door == null || door.IsDisposed)
                        continue;

                    int side = DoorSide(door, room);
                    if (side < 0)
                        continue;

                    Rectangle bounds = door.Bounds;
                    float centerX = bounds.X + bounds.Width * 0.5f;
                    float centerY = bounds.Y + bounds.Height * 0.5f;
                    float dx = player.X - centerX;
                    float dy = player.Y - centerY;
                    float distance = (float)Math.Sqrt(dx * dx + dy * dy);
                    if (distance < s_doorDistances[side])
                        s_doorDistances[side] = distance;
                }
            }

            for (int side = 0; side < DoorSlots; side++)
            {
                if (s_doorDistances[side] == float.MaxValue)
                    values[DoorOffset + side] = -1f;
                else
                    values[DoorOffset + side] = Clamp(s_doorDistances[side] / RoomDistanceScale, 0f, 1f);
            }
        }

        private static int DoorSide(DoorObj door, RoomObj room)
        {
            if (door.DoorPosition == "Left")
                return 0;
            if (door.DoorPosition == "Right")
                return 1;
            if (door.DoorPosition == "Top")
                return 2;
            if (door.DoorPosition == "Bottom")
                return 3;

            // Special doors (e.g. DoorPosition "None") use their position relative to the room center.
            Rectangle bounds = door.Bounds;
            float doorX = bounds.X + bounds.Width * 0.5f;
            float doorY = bounds.Y + bounds.Height * 0.5f;
            float roomCenterX = room.X + room.Width * 0.5f;
            float roomCenterY = room.Y + room.Height * 0.5f;
            float normalizedX = room.Width > 0 ? (doorX - roomCenterX) / room.Width : 0f;
            float normalizedY = room.Height > 0 ? (doorY - roomCenterY) / room.Height : 0f;
            if (Math.Abs(normalizedX) >= Math.Abs(normalizedY))
                return normalizedX >= 0f ? 1 : 0;
            return normalizedY >= 0f ? 3 : 2;
        }

        private static float Clamp(float value, float min, float max)
        {
            if (float.IsNaN(value) || float.IsInfinity(value))
                return 0f;
            if (value < min)
                return min;
            if (value > max)
                return max;
            return value;
        }
    }
}
