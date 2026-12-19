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
        // RL: full-room map anchored at the room's top-left corner. 66x24 tiles at
        // 60px covers the largest regular multi-screen room (3x2 screens = 3960x1440).
        public const int MapChannels = 2; // 0 = terrain solid, 1 = enemy presence
        public const int MapCols = 66;
        public const int MapRows = 24;
        public const int MapChannelSize = MapCols * MapRows;
        public const int DoorSlots = 4;
        public const int DoorFeatures = 4; // present, distance, relative dx, relative dy

        public const int EnemyOffset = PlayerFeatures;
        public const int ProjectileOffset = EnemyOffset + EnemySlots * EnemyFeatures;
        public const int MapOffset = ProjectileOffset + ProjectileSlots * ProjectileFeatures;
        public const int DoorOffset = MapOffset + MapChannels * MapChannelSize;
        public const int Length = DoorOffset + DoorSlots * DoorFeatures; // 3236

        private const float TileSize = 60f;
        private const float RelativePositionScale = 1320f;
        private const float PlayerVelocityScale = 1000f;
        private const float ProjectileVelocityScale = 1200f;

        private static readonly EnemyObj[] s_enemySlots = new EnemyObj[EnemySlots];
        private static readonly float[] s_enemyDistances = new float[EnemySlots];
        private static readonly ProjectileObj[] s_projectileSlots = new ProjectileObj[ProjectileSlots];
        private static readonly float[] s_projectileDistances = new float[ProjectileSlots];
        private static readonly float[] s_doorDistances = new float[DoorSlots];
        private static readonly float[] s_doorCenterX = new float[DoorSlots];
        private static readonly float[] s_doorCenterY = new float[DoorSlots];
        private static readonly float[] s_terrainMap = new float[MapChannelSize];
        private static readonly float[] s_enemyMap = new float[MapChannelSize];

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
            FillMap(values, player, room);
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
            Rectangle roomBounds = room.Bounds;
            InsertEnemies(room.EnemyList, playerX, playerY, roomBounds);
            InsertEnemies(room.TempEnemyList, playerX, playerY, roomBounds);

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

        private static void InsertEnemies(System.Collections.Generic.List<EnemyObj> enemies,
            float playerX, float playerY, Rectangle roomBounds)
        {
            if (enemies == null)
                return;

            for (int i = 0; i < enemies.Count; i++)
            {
                EnemyObj enemy = enemies[i];
                if (enemy == null || enemy.IsDisposed || enemy.IsKilled || enemy.Visible == false || enemy.CurrentHealth <= 0)
                    continue;
                // RL: ignore enemies knocked outside the room bounds (e.g. by attack knockback).
                if (roomBounds.Contains((int)enemy.X, (int)enemy.Y) == false)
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

        // RL: whole-room tile map anchored at the room's top-left corner. Channel 0
        // is solid terrain, channel 1 is enemy presence. Both channels are stored
        // contiguously, row-major (top-left to bottom-right), 66 cols x 24 rows.
        private static void FillMap(float[] values, PlayerObj player, RoomObj room)
        {
            Array.Clear(s_terrainMap, 0, MapChannelSize);
            Array.Clear(s_enemyMap, 0, MapChannelSize);

            int minTileX = (int)Math.Floor(room.X / TileSize);
            int minTileY = (int)Math.Floor(room.Y / TileSize);
            int maxTileX = minTileX + MapCols - 1;
            int maxTileY = minTileY + MapRows - 1;

            if (room.TerrainObjList != null)
            {
                for (int i = 0; i < room.TerrainObjList.Count; i++)
                {
                    TerrainObj terrain = room.TerrainObjList[i];
                    if (terrain == null || terrain.IsDisposed || terrain.IsCollidable == false)
                        continue;

                    Rectangle bounds = terrain.Bounds;
                    if (bounds.Width <= 0 || bounds.Height <= 0)
                        continue;

                    int tMinX = Math.Max(minTileX, (int)Math.Floor(bounds.Left / TileSize));
                    int tMaxX = Math.Min(maxTileX, (int)Math.Floor((bounds.Right - 0.0001f) / TileSize));
                    int tMinY = Math.Max(minTileY, (int)Math.Floor(bounds.Top / TileSize));
                    int tMaxY = Math.Min(maxTileY, (int)Math.Floor((bounds.Bottom - 0.0001f) / TileSize));
                    for (int tileY = tMinY; tileY <= tMaxY; tileY++)
                    {
                        int rowOffset = (tileY - minTileY) * MapCols;
                        for (int tileX = tMinX; tileX <= tMaxX; tileX++)
                            s_terrainMap[rowOffset + (tileX - minTileX)] = 1f;
                    }
                }
            }

            Rectangle roomBounds = room.Bounds;
            InsertEnemyMap(room.EnemyList, minTileX, minTileY, maxTileX, maxTileY, roomBounds);
            InsertEnemyMap(room.TempEnemyList, minTileX, minTileY, maxTileX, maxTileY, roomBounds);

            int terrainBase = MapOffset;
            int enemyBase = MapOffset + MapChannelSize;
            for (int i = 0; i < MapChannelSize; i++)
            {
                values[terrainBase + i] = s_terrainMap[i];
                values[enemyBase + i] = s_enemyMap[i];
            }
        }

        private static void InsertEnemyMap(System.Collections.Generic.List<EnemyObj> enemies,
            int minTileX, int minTileY, int maxTileX, int maxTileY, Rectangle roomBounds)
        {
            if (enemies == null)
                return;

            for (int i = 0; i < enemies.Count; i++)
            {
                EnemyObj enemy = enemies[i];
                if (enemy == null || enemy.IsDisposed || enemy.IsKilled || enemy.Visible == false || enemy.CurrentHealth <= 0)
                    continue;
                // RL: ignore enemies knocked outside the room bounds.
                if (roomBounds.Contains((int)enemy.X, (int)enemy.Y) == false)
                    continue;

                int tileX = (int)Math.Floor(enemy.X / TileSize);
                int tileY = (int)Math.Floor(enemy.Y / TileSize);
                if (tileX < minTileX || tileX > maxTileX || tileY < minTileY || tileY > maxTileY)
                    continue;

                s_enemyMap[(tileY - minTileY) * MapCols + (tileX - minTileX)] = 1f;
            }
        }

        // RL: per side (left, right, top, bottom) features are
        // [present, normalized_distance, relative_dx, relative_dy].
        // dx/dy point from the player to the nearest door center on that side,
        // normalized by room width/height, so the agent knows whether a door is
        // above, below, left, or right of its current position.
        private static void FillDoors(float[] values, PlayerObj player, RoomObj room)
        {
            for (int side = 0; side < DoorSlots; side++)
            {
                s_doorDistances[side] = float.MaxValue;
                s_doorCenterX[side] = 0f;
                s_doorCenterY[side] = 0f;
            }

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
                    {
                        s_doorDistances[side] = distance;
                        s_doorCenterX[side] = centerX;
                        s_doorCenterY[side] = centerY;
                    }
                }
            }

            float roomWidth = room.Width > 0 ? room.Width : 1f;
            float roomHeight = room.Height > 0 ? room.Height : 1f;
            float roomDiagonal = (float)Math.Sqrt(roomWidth * roomWidth + roomHeight * roomHeight);

            for (int side = 0; side < DoorSlots; side++)
            {
                int index = DoorOffset + side * DoorFeatures;
                if (s_doorDistances[side] == float.MaxValue)
                {
                    values[index] = 0f;
                    values[index + 1] = 0f;
                    values[index + 2] = 0f;
                    values[index + 3] = 0f;
                    continue;
                }

                values[index] = 1f;
                values[index + 1] = Clamp(s_doorDistances[side] / roomDiagonal, 0f, 1f);
                values[index + 2] = Clamp((s_doorCenterX[side] - player.X) / roomWidth, -1f, 1f);
                values[index + 3] = Clamp((s_doorCenterY[side] - player.Y) / roomHeight, -1f, 1f);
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
