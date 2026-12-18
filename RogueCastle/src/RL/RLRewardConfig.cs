namespace RogueCastle
{
    // RL: tunable Phase 7 reward weights and termination limits.
    public static class RLRewardConfig
    {
        // Positive HP dealt to enemies: +DamageDealtPerHp per HP.
        public static float DamageDealtPerHp = 0.01f;
        // HP lost by the player: -DamageTakenPerHp per HP.
        public static float DamageTakenPerHp = 0.05f;
        // Gold collected: +GoldPerUnit per gold.
        public static float GoldPerUnit = 0.01f;
        // Entering a new (never-visited-this-episode) room: +RoomEnteredReward.
        public static float RoomEnteredReward = 5.0f;
        // Player death: -DeathPenalty (latch once per episode).
        public static float DeathPenalty = 10.0f;
        // Per agent STEP: -StepPenalty.
        public static float StepPenalty = 0.01f;
        // Small reward when the player actually moves horizontally on a counted step.
        public static float ProgressRewardPerStep = 0.005f;
        public static float ProgressPositionEpsilon = 0.25f;
        // One-time extra loss when StuckStepLimit truncates the episode.
        public static float StuckPenalty = 30.0f;

        // Returning to the first castle room (where the last boss door is): -CastleEntranceRevisitPenalty.
        public static float CastleEntranceRevisitPenalty = 100.0f;

        // Re-entering any other already-visited room: -RoomRevisitPenalty per previous visit
        // (1st revisit -10, 2nd -20, ... so repeated room looping escalates).
        public static float RoomRevisitPenalty = 10.0f;

        // Episode termination limits.
        public static int MaxEpisodeSteps = 5000;
        public static int StuckStepLimit = 300;
        public static float StuckPositionEpsilon = 1.0f;
    }

    public struct RLRewardBreakdown
    {
        public float DamageDealt;
        public float DamageTaken;
        public float Gold;
        public float Room;
        public float Death;
        public float Backtrack;
        public float RoomLoop;
        public float Progress;
        public float StepPenalty;
        public float Stuck;

        public float Total
        {
            get { return DamageDealt + DamageTaken + Gold + Room + Death + Backtrack + RoomLoop + Progress + StepPenalty + Stuck; }
        }
    }
}
