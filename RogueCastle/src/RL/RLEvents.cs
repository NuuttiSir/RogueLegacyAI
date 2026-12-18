using System;
using System.Collections.Generic;
using System.Globalization;

namespace RogueCastle
{
    // RL: event accumulator for Phase 7 rewards and termination tracking.
    public static class RLEvents
    {
        private static float m_stepDamageDealt;
        private static float m_stepDamageTaken;
        private static int m_stepGold;
        private static int m_stepRoomsEntered;
        private static int m_stepBacktracks;
        private static int m_stepRoomLoops;
        private static bool m_stepPlayerDied;
        private static int m_stepEventCount;

        private static int m_episodeSteps;
        private static int m_stuckSteps;
        private static bool m_truncated;
        private static bool m_stuckPenaltyPaid;
        private static bool m_episodeDied;

        private static bool m_hasProgressRoom;
        private static string m_progressRoomName;
        private static int m_progressRoomX;
        private static int m_progressRoomY;
        private static float m_progressMaxX;

        private static bool m_hasLastRoom;
        private static string m_lastRoomName;
        private static int m_lastRoomX;
        private static int m_lastRoomY;
        private static readonly Dictionary<string, int> m_roomVisits = new Dictionary<string, int>();
        private static bool m_currentRoomRewardable = true;

        public static int EpisodeSteps
        {
            get { return m_episodeSteps; }
        }

        public static int StuckSteps
        {
            get { return m_stuckSteps; }
        }

        public static bool Truncated
        {
            get { return m_truncated; }
        }

        public static void ResetEpisode()
        {
            ResetStep();
            m_episodeSteps = 0;
            m_stuckSteps = 0;
            m_truncated = false;
            m_stuckPenaltyPaid = false;
            m_episodeDied = false;
            m_hasProgressRoom = false;
            m_progressRoomName = null;
            m_progressRoomX = 0;
            m_progressRoomY = 0;
            m_progressMaxX = 0f;
            m_hasLastRoom = false;
            m_lastRoomName = null;
            m_lastRoomX = 0;
            m_lastRoomY = 0;
            m_roomVisits.Clear();
            m_currentRoomRewardable = true;
        }

        // RL: exclude the starting hub / castle level-up area from all reward events.
        private static bool IsRoomRewardable(RoomObj room)
        {
            if (room == null)
                return false;
            if (room is StartingRoomObj)
                return false;
            if (room.Name == "Start")
                return false;
            if (room.LevelType == GameTypes.LevelType.NONE)
                return false;
            return true;
        }

        private static void ResetStep()
        {
            m_stepDamageDealt = 0f;
            m_stepDamageTaken = 0f;
            m_stepGold = 0;
            m_stepRoomsEntered = 0;
            m_stepBacktracks = 0;
            m_stepRoomLoops = 0;
            m_stepPlayerDied = false;
            m_stepEventCount = 0;
        }

        public static void RecordDamageDealt(int amount)
        {
            if (amount <= 0 || m_currentRoomRewardable == false)
                return;
            if (RLBridge.AIEnabled)
            {
                m_stepDamageDealt += amount;
                m_stepEventCount++;
            }
            if (RLRewardLog.Enabled)
                RLRewardLog.RecordDamageDealt(amount);
        }

        public static void RecordDamageTaken(int amount)
        {
            if (amount <= 0 || m_currentRoomRewardable == false)
                return;
            if (RLBridge.AIEnabled)
            {
                m_stepDamageTaken += amount;
                m_stepEventCount++;
            }
            if (RLRewardLog.Enabled)
                RLRewardLog.RecordDamageTaken(amount);
        }

        public static void RecordGoldCollected(int amount)
        {
            if (amount <= 0 || m_currentRoomRewardable == false)
                return;
            if (RLBridge.AIEnabled)
            {
                m_stepGold += amount;
                m_stepEventCount++;
            }
            if (RLRewardLog.Enabled)
                RLRewardLog.RecordGoldCollected(amount);
        }

        public static void RecordRoomEntered(RoomObj room)
        {
            if (room == null)
                return;
            bool aiEnabled = RLBridge.AIEnabled;
            bool logEnabled = RLRewardLog.Enabled;
            if (aiEnabled == false && logEnabled == false)
                return;

            int roomX = (int)room.X;
            int roomY = (int)room.Y;
            bool firstRoom = m_hasLastRoom == false;
            bool changed = firstRoom
                || room.Name != m_lastRoomName
                || roomX != m_lastRoomX
                || roomY != m_lastRoomY;
            if (changed == false)
                return;

            m_hasLastRoom = true;
            m_lastRoomName = room.Name;
            m_lastRoomX = roomX;
            m_lastRoomY = roomY;
            m_currentRoomRewardable = IsRoomRewardable(room);
            string roomKey = (room.Name ?? string.Empty) + "|" +
                roomX.ToString(CultureInfo.InvariantCulture) + "|" +
                roomY.ToString(CultureInfo.InvariantCulture);
            if (firstRoom)
            {
                if (aiEnabled == false && logEnabled)
                {
                    m_episodeDied = false; // RL: a new manual run may enter its starting room baseline.
                    m_roomVisits.Clear();
                }
                m_roomVisits[roomKey] = 1;
                if (logEnabled)
                    RLRewardLog.RecordRunStarted(room);
            }
            else
            {
                int priorVisits;
                bool newRoom = m_roomVisits.TryGetValue(roomKey, out priorVisits) == false;
                if (newRoom)
                {
                    priorVisits = 0;
                    m_roomVisits[roomKey] = 1;
                }
                else
                {
                    m_roomVisits[roomKey] = priorVisits + 1;
                }

                bool isCastleEntrance = room is CastleEntranceRoomObj || room.Name == "CastleEntrance";
                if (aiEnabled)
                {
                    if (newRoom && m_currentRoomRewardable)
                        m_stepRoomsEntered++;
                    if (newRoom == false && m_currentRoomRewardable)
                    {
                        if (isCastleEntrance)
                            m_stepBacktracks++;
                        else
                            m_stepRoomLoops += priorVisits;
                    }
                    m_stepEventCount++;
                }
                if (logEnabled && newRoom && m_currentRoomRewardable)
                    RLRewardLog.RecordRoomEntered(room);
                else if (logEnabled && newRoom == false && m_currentRoomRewardable)
                {
                    if (isCastleEntrance)
                        RLRewardLog.RecordBacktrack(room);
                    else
                        RLRewardLog.RecordRoomLoop(room, priorVisits);
                }
            }
        }

        public static void RecordPlayerDeath()
        {
            bool aiEnabled = RLBridge.AIEnabled;
            bool logEnabled = RLRewardLog.Enabled;
            if (aiEnabled == false && logEnabled == false)
                return;
            if (m_episodeDied)
                return;

            m_episodeDied = true;
            if (aiEnabled)
            {
                m_stepPlayerDied = true;
                m_stepEventCount++;
            }
            if (logEnabled)
                RLRewardLog.RecordDeath();
            if (aiEnabled == false)
            {
                // RL: the next manual run starts with a fresh room baseline.
                m_hasLastRoom = false;
                m_lastRoomName = null;
                m_lastRoomX = 0;
                m_lastRoomY = 0;
            }
        }

        public static RLRewardBreakdown ConsumeStep(bool countedStep, PlayerObj player, out bool truncated)
        {
            RLRewardBreakdown breakdown = new RLRewardBreakdown();
            breakdown.DamageDealt = m_stepDamageDealt * RLRewardConfig.DamageDealtPerHp;
            breakdown.DamageTaken = -(m_stepDamageTaken * RLRewardConfig.DamageTakenPerHp);
            breakdown.Gold = m_stepGold * RLRewardConfig.GoldPerUnit;
            breakdown.Room = m_stepRoomsEntered * RLRewardConfig.RoomEnteredReward;
            breakdown.Death = m_stepPlayerDied ? -RLRewardConfig.DeathPenalty : 0f;
            breakdown.Backtrack = -(m_stepBacktracks * RLRewardConfig.CastleEntranceRevisitPenalty);
            breakdown.RoomLoop = -(m_stepRoomLoops * RLRewardConfig.RoomRevisitPenalty);
            breakdown.StepPenalty = countedStep ? -RLRewardConfig.StepPenalty : 0f;

            if (countedStep)
            {
                m_episodeSteps++;
                bool madeProgress = false;
                if (player != null)
                {
                    // RL: reward only new rightward progress within the current room.
                    // Backtracking, pacing, and left/right oscillation net zero progress.
                    bool roomChanged = m_hasProgressRoom == false
                        || m_lastRoomName != m_progressRoomName
                        || m_lastRoomX != m_progressRoomX
                        || m_lastRoomY != m_progressRoomY;
                    if (roomChanged)
                    {
                        m_hasProgressRoom = true;
                        m_progressRoomName = m_lastRoomName;
                        m_progressRoomX = m_lastRoomX;
                        m_progressRoomY = m_lastRoomY;
                        m_progressMaxX = player.X;
                    }
                    if (player.IsKilled == false
                        && player.X > m_progressMaxX + RLRewardConfig.ProgressPositionEpsilon)
                    {
                        m_progressMaxX = player.X;
                        breakdown.Progress = RLRewardConfig.ProgressRewardPerStep;
                        madeProgress = true;
                    }
                }

                // RL: a meaningful new-room/combat event or new forward progress resets stuck.
                // Twitching over already-covered ground does not reset the stuck timer.
                if (madeProgress || m_stepEventCount > 0)
                    m_stuckSteps = 0;
                else
                    m_stuckSteps++;

                if (m_episodeSteps >= RLRewardConfig.MaxEpisodeSteps
                    || m_stuckSteps >= RLRewardConfig.StuckStepLimit)
                    m_truncated = true;

                if (m_stuckSteps >= RLRewardConfig.StuckStepLimit && m_stuckPenaltyPaid == false)
                {
                    m_stuckPenaltyPaid = true;
                    breakdown.Stuck = -RLRewardConfig.StuckPenalty;
                    if (RLRewardLog.Enabled)
                        RLRewardLog.RecordStuck();
                }
            }
            else
            {
                m_stuckSteps = 0;
                m_truncated = false;
            }

            truncated = m_truncated;
            ResetStep();
            return breakdown;
        }
    }
}
