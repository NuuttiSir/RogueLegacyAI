namespace RogueCastle
{
    // RL: tunable Phase 7 reward weights and termination limits.
    public static class RLRewardConfig
    {
        // Positive HP dealt to enemies: +DamageDealtPerHp per HP.
        public static float DamageDealtPerHp = 0.01f;
        // HP lost by the player: -DamageTakenPerHp per HP.
        public static float DamageTakenPerHp = 0.02f;
        // Gold collected: +GoldPerUnit per gold.
        public static float GoldPerUnit = 0.001f;
        // Entering a different room: +RoomEnteredReward.
        public static float RoomEnteredReward = 1.0f;
        // Player death: -DeathPenalty (latch once per episode).
        public static float DeathPenalty = 10.0f;
        // Per agent STEP: -StepPenalty.
        public static float StepPenalty = 0.001f;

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
        public float StepPenalty;

        public float Total
        {
            get { return DamageDealt + DamageTaken + Gold + Room + Death + StepPenalty; }
        }
    }
}
