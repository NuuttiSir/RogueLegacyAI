using System;
using System.Globalization;
using System.IO;
using System.Text;

namespace RogueCastle
{
    // RL: side-quest live reward ledger for manual play, enabled with RL_REWARD_LOG=<path>.
    public static class RLRewardLog
    {
        private static bool m_initialized;
        private static bool m_enabled;
        private static string m_path;
        private static StreamWriter m_writer;
        private static float m_runTotal;

        public static bool Enabled
        {
            get
            {
                EnsureInitialized();
                return m_enabled;
            }
        }

        public static void Initialize()
        {
            EnsureInitialized();
        }

        private static void EnsureInitialized()
        {
            if (m_initialized)
                return;
            m_initialized = true;

            string raw = Environment.GetEnvironmentVariable("RL_REWARD_LOG");
            if (string.IsNullOrEmpty(raw))
                return;

            raw = raw.Trim();
            if (raw.Length == 0)
                return;
            if (raw == "1" || string.Equals(raw, "true", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(raw, "yes", StringComparison.OrdinalIgnoreCase))
                raw = "rewards.log";
            else if (raw.StartsWith("~/", StringComparison.Ordinal) || raw == "~")
            {
                string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                raw = raw == "~" ? home : Path.Combine(home, raw.Substring(2));
            }

            try
            {
                string fullPath = Path.GetFullPath(raw);
                string directory = Path.GetDirectoryName(fullPath);
                if (!string.IsNullOrEmpty(directory) && Directory.Exists(directory) == false)
                    Directory.CreateDirectory(directory);

                FileStream stream = new FileStream(fullPath, FileMode.Append, FileAccess.Write, FileShare.ReadWrite);
                m_writer = new StreamWriter(stream, new UTF8Encoding(false));
                m_writer.AutoFlush = true;
                m_path = fullPath;
                m_enabled = true;
                m_runTotal = 0f;

                WriteLine("");
                WriteLine("=== Rogue Legacy reward ledger (started " +
                    DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + ") ===");
                Console.WriteLine("[RL] Reward ledger: " + m_path);
            }
            catch (Exception ex)
            {
                m_enabled = false;
                m_writer = null;
                Console.Error.WriteLine("[RL] Reward ledger disabled: " + ex.Message);
            }
        }

        public static void RecordRunStarted(RoomObj room)
        {
            if (Enabled == false)
                return;

            m_runTotal = 0f;
            WriteLine("");
            WriteLine("--- run started " +
                DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) +
                (room != null ? " at " + DescribeRoom(room) : "") + " ---");
        }

        public static void RecordDamageDealt(int hp)
        {
            if (Enabled == false || hp <= 0)
                return;
            LogEvent("DAMAGE DEALT", hp * RLRewardConfig.DamageDealtPerHp,
                hp.ToString(CultureInfo.InvariantCulture) + " HP dealt");
        }

        public static void RecordDamageTaken(int hp)
        {
            if (Enabled == false || hp <= 0)
                return;
            LogEvent("DAMAGE TAKEN", -(hp * RLRewardConfig.DamageTakenPerHp),
                hp.ToString(CultureInfo.InvariantCulture) + " HP taken");
        }

        public static void RecordGoldCollected(int gold)
        {
            if (Enabled == false || gold <= 0)
                return;
            LogEvent("GOLD COLLECTED", gold * RLRewardConfig.GoldPerUnit,
                gold.ToString(CultureInfo.InvariantCulture) + " gold");
        }

        public static void RecordRoomEntered(RoomObj room)
        {
            if (Enabled == false || room == null)
                return;
            LogEvent("ROOM ENTERED", RLRewardConfig.RoomEnteredReward, DescribeRoom(room));
        }

        public static void RecordBacktrack(RoomObj room)
        {
            if (Enabled == false || room == null)
                return;
            LogEvent("BACKTRACK", -RLRewardConfig.CastleEntranceRevisitPenalty,
                "returned to " + DescribeRoom(room));
        }

        public static void RecordRoomLoop(RoomObj room, int priorVisits)
        {
            if (Enabled == false || room == null || priorVisits <= 0)
                return;
            LogEvent("ROOM LOOP", -(priorVisits * RLRewardConfig.RoomRevisitPenalty),
                "revisited " + DescribeRoom(room) + " (visit " +
                (priorVisits + 1).ToString(CultureInfo.InvariantCulture) + ")");
        }

        public static void RecordDeath()
        {
            if (Enabled == false)
                return;
            LogEvent("DEATH", -RLRewardConfig.DeathPenalty, "run ended");
        }

        public static void RecordStuck()
        {
            if (Enabled == false)
                return;
            LogEvent("STUCK", -RLRewardConfig.StuckPenalty, "stood still too long");
        }

        public static void Shutdown()
        {
            if (m_initialized == false || m_writer == null)
                return;

            WriteLine("=== reward ledger closed " +
                DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + " ===");
            try
            {
                m_writer.Flush();
                m_writer.Dispose();
            }
            catch (Exception)
            {
            }
            m_writer = null;
            m_enabled = false;
        }

        private static void LogEvent(string label, float delta, string detail)
        {
            if (Enabled == false || m_writer == null)
                return;

            m_runTotal += delta;
            string line = "[" + DateTime.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture) + "] " +
                label.PadRight(15) + " " +
                FormatSigned(delta).PadLeft(9) + "   total: " +
                FormatSigned(m_runTotal).PadLeft(9);
            if (string.IsNullOrEmpty(detail) == false)
                line += "   " + detail;
            WriteLine(line);
        }

        private static string FormatSigned(float value)
        {
            return value.ToString("+0.000;-0.000;0.000", CultureInfo.InvariantCulture);
        }

        private static string DescribeRoom(RoomObj room)
        {
            string name = string.IsNullOrEmpty(room.Name) ? "Room" : room.Name;
            return name + " [" + room.LevelType.ToString() + "] @ " +
                ((int)room.X).ToString(CultureInfo.InvariantCulture) + "," +
                ((int)room.Y).ToString(CultureInfo.InvariantCulture);
        }

        private static void WriteLine(string line)
        {
            if (m_writer == null)
                return;
            try
            {
                m_writer.WriteLine(line);
            }
            catch (Exception ex)
            {
                m_enabled = false;
                Console.Error.WriteLine("[RL] Reward ledger write failed: " + ex.Message);
            }
        }
    }
}
