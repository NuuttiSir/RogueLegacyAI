using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using DS2DEngine;
using InputSystem;

namespace RogueCastle
{
    // RL: how enemies behave in AI runs (RL_ENEMIES=normal|static|none).
    public enum RLEnemyMode
    {
        Normal, // Vanilla enemy AI.
        Static, // Enemies stay at their spawn spot and never run AI or attacks.
        None    // Enemies are stripped from every room and never spawn.
    }

    // RL: localhost TCP bridge implementing the Phase 2 lockstep protocol.
    public static class RLBridge
    {
        private enum CommandType
        {
            None,
            Reset,
            Step,
            Close
        }

        private struct Command
        {
            public CommandType Type;
            public int Value;
        }

        private const int DefaultPort = 5555;
        private const int DefaultTimeoutMs = 30000;
        private const int DefaultFrameSkip = 4;

        // RL: fixed 1/60 s timestep expressed in TimeSpan ticks (matches FNA's 60 fps constant).
        public const long FixedTimestepTicks = 166667;

        // RL: logical input buttons encoded as a bitmask.
        private const int ButtonLeft = 1 << 0;
        private const int ButtonRight = 1 << 1;
        private const int ButtonJump = 1 << 2;
        private const int ButtonAttack = 1 << 3;
        private const int ButtonBlock = 1 << 4;
        private const int ButtonDashLeft = 1 << 5;
        private const int ButtonDashRight = 1 << 6;
        private const int ButtonUp = 1 << 7;
        private const int ButtonDown = 1 << 8;
        private const int ButtonSpell = 1 << 9;

        private static bool m_configured;
        private static bool m_initialized;
        private static bool m_aiEnabled;
        private static bool m_closed;
        private static int m_frameSkip = DefaultFrameSkip;
        private static RLEnemyMode m_enemyMode = RLEnemyMode.Normal;
        private static bool m_noRender;
        private static bool m_realTime;
        private static float m_realTimeSpeed = 1f;
        private static long m_realTimeNextTicks;
        private static int m_framesRemaining;
        private static Game m_game;
        private static TcpListener m_listener;
        private static TcpClient m_client;
        private static StreamReader m_reader;
        private static StreamWriter m_writer;
        private static Command m_pendingCommand;
        private static bool m_hasPendingCommand;
        private static int m_currentAction;
        private static bool m_observationCountsAsStep;
        private static readonly float[] m_observation = new float[RLObservation.Length];
        private static int m_currentButtons;
        private static int m_previousButtons;
        private static int m_justPressedButtons;
        private static int m_stepCount;
        private static int m_resetSeed;

        public static bool AIEnabled
        {
            get { return m_aiEnabled; }
        }

        public static int FrameSkip
        {
            get { return m_frameSkip; }
        }

        // RL: enemy handling for the current run; always Normal outside AI mode.
        public static RLEnemyMode EnemyMode
        {
            get { return m_aiEnabled ? m_enemyMode : RLEnemyMode.Normal; }
        }

        public static bool NoRender
        {
            get { return m_aiEnabled && m_noRender; }
        }

        public static bool RealTime
        {
            get { return m_aiEnabled && m_realTime; }
        }

        public static int CurrentAction
        {
            get { return m_currentAction; }
        }

        // RL: read AI mode environment settings early (before content loads).
        public static void Configure(Game game)
        {
            if (m_configured)
                return;
            m_configured = true;

            string aiValue = Environment.GetEnvironmentVariable("RL_AI");
            m_aiEnabled = aiValue != null && aiValue.Trim() == "1";
            if (m_aiEnabled == false)
                return;

            if (game != null)
            {
                game.IsFixedTimeStep = false;
                if (game.graphics != null)
                    game.graphics.SynchronizeWithVerticalRetrace = false;
            }

            // RL: AI mode always loads rooms directly and never touches save files.
            LevelEV.LOAD_SPLASH_SCREEN = false;
            LevelEV.LOAD_TITLE_SCREEN = false;
            LevelEV.RUN_TESTROOM = false;
            LevelEV.RUN_TUTORIAL = false;
            LevelEV.DISABLE_SAVING = true;
            LevelEV.ENABLE_OFFSCREEN_CONTROL = true; // RL: background training windows must keep simulating.
            GameObj.RLManualAnimationUpdates = true;

            m_frameSkip = GetFrameSkip();
            m_enemyMode = GetEnemyMode();
            string noRenderValue = Environment.GetEnvironmentVariable("RL_NO_RENDER");
            m_noRender = noRenderValue != null && noRenderValue.Trim() == "1";
            string realTimeValue = Environment.GetEnvironmentVariable("RL_REAL_TIME");
            m_realTime = realTimeValue != null &&
                (realTimeValue.Trim() == "1" || string.Equals(realTimeValue.Trim(), "true", StringComparison.OrdinalIgnoreCase));
            string speedValue = Environment.GetEnvironmentVariable("RL_REAL_TIME_SPEED");
            float speed;
            if (string.IsNullOrEmpty(speedValue) == false
                && float.TryParse(speedValue.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out speed)
                && speed > 0f)
                m_realTimeSpeed = speed;
            string speedSuffix = (m_realTime && Math.Abs(m_realTimeSpeed - 1f) > 0.001f)
                ? ", real_time_speed=" + m_realTimeSpeed.ToString(CultureInfo.InvariantCulture)
                : "";
            Console.WriteLine("[RL] AI mode: frame_skip=" + m_frameSkip.ToString(CultureInfo.InvariantCulture) +
                ", enemies=" + m_enemyMode.ToString().ToLowerInvariant() +
                ", no_render=" + (m_noRender ? "1" : "0") +
                ", fixed_dt=1/60s, audio=disabled" +
                (m_realTime ? ", real_time=1" + speedSuffix + "." : "."));
        }

        public static void Initialize(Game game)
        {
            if (m_initialized)
                return;
            m_initialized = true;
            m_game = game;

            if (m_configured == false)
                Configure(game);
            if (m_aiEnabled == false)
                return;

            // RL: route logical action queries through the action mask.
            InputMap.RLInputPressedOverride = IsInputPressed;
            InputMap.RLInputJustPressedOverride = IsInputJustPressed;
            ResetInputState();

            int port = GetPort();
            try
            {
                m_listener = new TcpListener(IPAddress.Loopback, port);
                m_listener.Start();
                Console.WriteLine("[RL] Bridge listening on 127.0.0.1:" + port.ToString(CultureInfo.InvariantCulture) + ". Waiting for Python connection...");

                m_client = m_listener.AcceptTcpClient();
                m_client.NoDelay = true;
                m_client.ReceiveTimeout = DefaultTimeoutMs;
                m_client.SendTimeout = DefaultTimeoutMs;

                NetworkStream stream = m_client.GetStream();
                stream.ReadTimeout = DefaultTimeoutMs;
                stream.WriteTimeout = DefaultTimeoutMs;

                m_reader = new StreamReader(stream, new UTF8Encoding(false), false, 4096);
                m_writer = new StreamWriter(stream, new UTF8Encoding(false), 4096);
                m_writer.NewLine = "\n";
                m_writer.AutoFlush = true;

                Console.WriteLine("[RL] Python client connected.");
            }
            catch (Exception ex)
            {
                FailAndExit("Failed to start bridge: " + ex.Message);
            }
        }

        // RL: consume the command that was read at the end of the previous frame.
        public static bool BeginFrame(Game game)
        {
            if (m_aiEnabled == false)
                return true;
            if (m_closed)
                return false;
            if (m_realTime)
                WaitRealTimeFrame();

            // RL: continuation update inside a multi-frame step; keep held state and clear edge.
            if (m_framesRemaining > 0)
            {
                m_justPressedButtons = 0;
                return true;
            }

            if (m_hasPendingCommand == false)
            {
                if (ReadNextCommand() == false)
                    return false;
            }

            Command command = m_pendingCommand;
            m_hasPendingCommand = false;

            switch (command.Type)
            {
                case CommandType.Step:
                    m_currentAction = command.Value;
                    UpdateInputState();
                    m_framesRemaining = m_frameSkip;
                    m_observationCountsAsStep = true;
                    break;
                case CommandType.Reset:
                    m_resetSeed = command.Value;
                    m_currentAction = 0;
                    ResetInputState();
                    Console.WriteLine("[RL] RESET " + command.Value.ToString(CultureInfo.InvariantCulture) + " received; resetting run.");
                    RLReset.StartFreshRun(command.Value);
                    m_framesRemaining = 1;
                    m_observationCountsAsStep = false;
                    m_realTimeNextTicks = 0;
                    Console.WriteLine("[RL] RESET " + command.Value.ToString(CultureInfo.InvariantCulture) + " complete.");
                    break;
                case CommandType.Close:
                    Console.WriteLine("[RL] CLOSE received; exiting game.");
                    m_closed = true;
                    ResetInputState();
                    Shutdown();
                    if (game != null)
                        game.Exit();
                    return false;
                default:
                    m_currentAction = 0;
                    UpdateInputState();
                    m_framesRemaining = 1;
                    m_observationCountsAsStep = true;
                    break;
            }

            return true;
        }

        // RL: after processing a frame, send the observation at step end and wait for the next command.
        public static void EndFrame(Game game)
        {
            if (m_aiEnabled == false || m_closed)
                return;

            // RL: keep running the same action for the remaining updates in this step.
            if (m_framesRemaining > 1)
            {
                m_framesRemaining--;
                return;
            }
            m_framesRemaining = 0;

            PlayerObj observerPlayer = null;
            if (game != null && Game.ScreenManager != null)
                observerPlayer = Game.ScreenManager.Player;
            bool truncated;
            RLRewardBreakdown breakdown = RLEvents.ConsumeStep(m_observationCountsAsStep, observerPlayer, out truncated);
            float reward = breakdown.Total;

            m_stepCount++;
            string json = BuildObservation(game, reward, truncated, breakdown);

            if (m_writer == null)
            {
                FailAndExit("Bridge writer unavailable.");
                return;
            }

            try
            {
                m_writer.WriteLine(json);
                m_writer.Flush();
            }
            catch (Exception ex)
            {
                FailAndExit("Failed to send observation: " + ex.Message);
                return;
            }

            if (m_closed)
                return;
            ReadNextCommand();
        }

        // RL: optional wall-clock pacing for watching rendered playback (1x = 60 updates/s).
        private static void WaitRealTimeFrame()
        {
            long period = (long)(Stopwatch.Frequency / (60.0 * m_realTimeSpeed));
            if (period <= 0)
                return;

            long now = Stopwatch.GetTimestamp();
            if (m_realTimeNextTicks == 0 || now - m_realTimeNextTicks > Stopwatch.Frequency)
                m_realTimeNextTicks = now;

            long target = m_realTimeNextTicks + period;
            while (true)
            {
                now = Stopwatch.GetTimestamp();
                long remaining = target - now;
                if (remaining <= 0)
                    break;

                long sleepTicks = remaining - (Stopwatch.Frequency / 1000);
                if (sleepTicks > 0)
                {
                    int sleepMs = (int)(sleepTicks * 1000 / Stopwatch.Frequency);
                    if (sleepMs > 0)
                        Thread.Sleep(sleepMs);
                }
                else
                {
                    Thread.SpinWait(200);
                }
            }
            m_realTimeNextTicks = target;
        }

        private static bool ReadNextCommand()
        {
            if (m_reader == null)
            {
                FailAndExit("Bridge reader unavailable.");
                return false;
            }

            while (true)
            {
                string line;
                try
                {
                    line = m_reader.ReadLine();
                }
                catch (Exception ex)
                {
                    FailAndExit("Failed to read command: " + ex.Message);
                    return false;
                }

                if (line == null)
                {
                    FailAndExit("Python client disconnected; exiting game.");
                    return false;
                }

                line = line.Trim();
                if (line.Length == 0)
                    continue;

                m_pendingCommand = ParseCommand(line);
                m_hasPendingCommand = true;
                return true;
            }
        }

        private static Command ParseCommand(string line)
        {
            Command command = new Command();
            command.Type = CommandType.None;
            command.Value = 0;

            string[] parts = line.Split(new char[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length == 0)
                return command;

            string verb = parts[0].ToUpperInvariant();
            if (verb == "CLOSE")
            {
                command.Type = CommandType.Close;
                return command;
            }

            if (verb == "STEP")
            {
                int action;
                if (parts.Length >= 2 && int.TryParse(parts[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out action))
                {
                    command.Type = CommandType.Step;
                    command.Value = action;
                }
                else
                {
                    Console.Error.WriteLine("[RL] Invalid STEP command: " + line);
                }
                return command;
            }

            if (verb == "RESET")
            {
                int seed;
                if (parts.Length >= 2 && int.TryParse(parts[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out seed))
                {
                    command.Type = CommandType.Reset;
                    command.Value = seed;
                }
                else
                {
                    Console.Error.WriteLine("[RL] Invalid RESET command: " + line);
                }
                return command;
            }

            Console.Error.WriteLine("[RL] Unknown command: " + line);
            return command;
        }

        private static string BuildObservation(Game game, float reward, bool truncated, RLRewardBreakdown breakdown)
        {
            PlayerObj player = null;
            if (game != null && Game.ScreenManager != null)
                player = Game.ScreenManager.Player;

            bool done = player != null && player.IsKilled;

            RLObservation.Fill(game, m_observation);

            StringBuilder builder = new StringBuilder(1792);
            builder.Append("{\"obs\":[");
            for (int i = 0; i < RLObservation.Length; i++)
            {
                if (i > 0)
                    builder.Append(',');
                AppendFloat(builder, m_observation[i]);
            }
            builder.Append("],\"reward\":");
            AppendFloat(builder, reward);
            builder.Append(",\"done\":");
            builder.Append(done ? "true" : "false");
            builder.Append(",\"truncated\":");
            builder.Append(truncated ? "true" : "false");
            builder.Append(",\"info\":{\"step\":");
            builder.Append(m_stepCount.ToString(CultureInfo.InvariantCulture));
            builder.Append(",\"episode_step\":");
            builder.Append(RLEvents.EpisodeSteps.ToString(CultureInfo.InvariantCulture));
            builder.Append(",\"stuck_steps\":");
            builder.Append(RLEvents.StuckSteps.ToString(CultureInfo.InvariantCulture));
            builder.Append(",\"action\":");
            builder.Append(m_currentAction.ToString(CultureInfo.InvariantCulture));
            builder.Append(",\"logic\":");
            builder.Append(player != null && player.IsLogicSetActive ? "true" : "false");
            builder.Append(",\"attack\":");
            builder.Append(player != null && player.IsAttacking ? "true" : "false");
            builder.Append(",\"locked\":");
            builder.Append(player != null && player.ControlsLocked ? "true" : "false");
            builder.Append(",\"reward_breakdown\":{\"damage_dealt\":");
            AppendFloat(builder, breakdown.DamageDealt);
            builder.Append(",\"damage_taken\":");
            AppendFloat(builder, breakdown.DamageTaken);
            builder.Append(",\"gold\":");
            AppendFloat(builder, breakdown.Gold);
            builder.Append(",\"room\":");
            AppendFloat(builder, breakdown.Room);
            builder.Append(",\"death\":");
            AppendFloat(builder, breakdown.Death);
            builder.Append(",\"backtrack\":");
            AppendFloat(builder, breakdown.Backtrack);
            builder.Append(",\"room_loop\":");
            AppendFloat(builder, breakdown.RoomLoop);
            builder.Append(",\"progress\":");
            AppendFloat(builder, breakdown.Progress);
            builder.Append(",\"step_penalty\":");
            AppendFloat(builder, breakdown.StepPenalty);
            builder.Append(",\"stuck\":");
            AppendFloat(builder, breakdown.Stuck);
            builder.Append("}}}");
            return builder.ToString();
        }

        // RL: map a discrete action id to held logical buttons.
        private static int ActionToButtons(int action)
        {
            switch (action)
            {
                case 0: return 0; // noop
                case 1: return ButtonLeft;
                case 2: return ButtonRight;
                case 3: return ButtonJump;
                case 4: return ButtonAttack;
                case 5: return ButtonLeft | ButtonJump;
                case 6: return ButtonRight | ButtonJump;
                case 7: return ButtonLeft | ButtonAttack;
                case 8: return ButtonRight | ButtonAttack;
                case 9: return ButtonDown | ButtonAttack;
                case 10: return ButtonDashRight;
                case 11: return ButtonSpell;
                case 12: return ButtonDown | ButtonJump; // drop through one-way ledges
                default: return 0;
            }
        }

        // RL: update held state and derive a one-frame edge mask for newly pressed buttons.
        private static void UpdateInputState()
        {
            int buttons = ActionToButtons(m_currentAction);
            m_previousButtons = m_currentButtons;
            m_currentButtons = buttons;
            m_justPressedButtons = m_currentButtons & ~m_previousButtons;
        }

        private static void ResetInputState()
        {
            m_currentButtons = 0;
            m_previousButtons = 0;
            m_justPressedButtons = 0;
        }

        private static int InputButtonForId(int id)
        {
            switch (id)
            {
                case InputMapType.PLAYER_LEFT1:
                case InputMapType.PLAYER_LEFT2:
                    return ButtonLeft;
                case InputMapType.PLAYER_RIGHT1:
                case InputMapType.PLAYER_RIGHT2:
                    return ButtonRight;
                case InputMapType.PLAYER_JUMP1:
                case InputMapType.PLAYER_JUMP2:
                    return ButtonJump;
                case InputMapType.PLAYER_ATTACK:
                    return ButtonAttack;
                case InputMapType.PLAYER_BLOCK:
                    return ButtonBlock;
                case InputMapType.PLAYER_DASHLEFT:
                    return ButtonDashLeft;
                case InputMapType.PLAYER_DASHRIGHT:
                    return ButtonDashRight;
                case InputMapType.PLAYER_UP1:
                case InputMapType.PLAYER_UP2:
                    return ButtonUp;
                case InputMapType.PLAYER_DOWN1:
                case InputMapType.PLAYER_DOWN2:
                    return ButtonDown;
                case InputMapType.PLAYER_SPELL1:
                    return ButtonSpell;
                default:
                    return 0;
            }
        }

        private static bool IsInputPressed(int id)
        {
            int button = InputButtonForId(id);
            return button != 0 && (m_currentButtons & button) != 0;
        }

        private static bool IsInputJustPressed(int id)
        {
            int button = InputButtonForId(id);
            return button != 0 && (m_justPressedButtons & button) != 0;
        }

        private static void AppendFloat(StringBuilder builder, float value)
        {
            if (float.IsNaN(value) || float.IsInfinity(value))
                value = 0f;
            builder.Append(value.ToString("R", CultureInfo.InvariantCulture));
        }

        private static int GetFrameSkip()
        {
            string raw = Environment.GetEnvironmentVariable("RL_FRAME_SKIP");
            if (string.IsNullOrEmpty(raw))
                return DefaultFrameSkip;

            int skip;
            if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out skip) && skip >= 1)
                return skip;

            Console.Error.WriteLine("[RL] Invalid RL_FRAME_SKIP '" + raw + "'; using " + DefaultFrameSkip.ToString(CultureInfo.InvariantCulture) + ".");
            return DefaultFrameSkip;
        }

        private static RLEnemyMode GetEnemyMode()
        {
            string raw = Environment.GetEnvironmentVariable("RL_ENEMIES");
            if (string.IsNullOrEmpty(raw))
                return RLEnemyMode.Normal;

            string value = raw.Trim();
            if (string.Equals(value, "none", StringComparison.OrdinalIgnoreCase))
                return RLEnemyMode.None;
            if (string.Equals(value, "static", StringComparison.OrdinalIgnoreCase))
                return RLEnemyMode.Static;
            if (string.Equals(value, "normal", StringComparison.OrdinalIgnoreCase))
                return RLEnemyMode.Normal;

            Console.Error.WriteLine("[RL] Invalid RL_ENEMIES '" + raw + "'; using normal.");
            return RLEnemyMode.Normal;
        }

        private static int GetPort()
        {
            string raw = Environment.GetEnvironmentVariable("RL_PORT");
            if (string.IsNullOrEmpty(raw))
                return DefaultPort;

            int port;
            if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out port) && port >= 1 && port <= 65535)
                return port;

            Console.Error.WriteLine("[RL] Invalid RL_PORT '" + raw + "'; using " + DefaultPort.ToString(CultureInfo.InvariantCulture) + ".");
            return DefaultPort;
        }

        private static void FailAndExit(string message)
        {
            if (m_closed)
                return;

            m_closed = true;
            m_hasPendingCommand = false;
            Console.Error.WriteLine("[RL] " + message);
            Shutdown();
            if (m_game != null)
                m_game.Exit();
        }

        public static void Shutdown()
        {
            try
            {
                if (m_writer != null)
                    m_writer.Dispose();
            }
            catch (Exception)
            {
            }

            try
            {
                if (m_reader != null)
                    m_reader.Dispose();
            }
            catch (Exception)
            {
            }

            try
            {
                if (m_client != null)
                    m_client.Close();
            }
            catch (Exception)
            {
            }

            try
            {
                if (m_listener != null)
                    m_listener.Stop();
            }
            catch (Exception)
            {
            }

            m_writer = null;
            m_reader = null;
            m_client = null;
            m_listener = null;
        }
    }
}
