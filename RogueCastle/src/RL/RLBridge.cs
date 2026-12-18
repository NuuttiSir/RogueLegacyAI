using System;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace RogueCastle
{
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

        private static bool m_initialized;
        private static bool m_aiEnabled;
        private static bool m_closed;
        private static Game m_game;
        private static TcpListener m_listener;
        private static TcpClient m_client;
        private static StreamReader m_reader;
        private static StreamWriter m_writer;
        private static Command m_pendingCommand;
        private static bool m_hasPendingCommand;
        private static int m_currentAction;
        private static int m_stepCount;
        private static int m_resetSeed;

        public static bool AIEnabled
        {
            get { return m_aiEnabled; }
        }

        public static int CurrentAction
        {
            get { return m_currentAction; }
        }

        public static void Initialize(Game game)
        {
            if (m_initialized)
                return;
            m_initialized = true;
            m_game = game;

            string aiValue = Environment.GetEnvironmentVariable("RL_AI");
            m_aiEnabled = aiValue != null && aiValue.Trim() == "1";
            if (m_aiEnabled == false)
                return;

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
                    break;
                case CommandType.Reset:
                    m_resetSeed = command.Value;
                    m_currentAction = 0;
                    Console.WriteLine("[RL] RESET " + command.Value.ToString(CultureInfo.InvariantCulture) + " received (reset logic deferred to Phase 5).");
                    break;
                case CommandType.Close:
                    Console.WriteLine("[RL] CLOSE received; exiting game.");
                    m_closed = true;
                    Shutdown();
                    if (game != null)
                        game.Exit();
                    return false;
                default:
                    m_currentAction = 0;
                    break;
            }

            return true;
        }

        // RL: after processing a frame, send the observation and wait for the next command.
        public static void EndFrame(Game game)
        {
            if (m_aiEnabled == false || m_closed)
                return;

            m_stepCount++;
            string json = BuildObservation(game);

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

        private static string BuildObservation(Game game)
        {
            float playerX = 0f;
            float playerY = 0f;
            float health = 0f;

            PlayerObj player = null;
            if (game != null && Game.ScreenManager != null)
                player = Game.ScreenManager.Player;

            if (player != null)
            {
                playerX = player.Position.X;
                playerY = player.Position.Y;
                health = player.CurrentHealth;
            }

            StringBuilder builder = new StringBuilder(128);
            builder.Append("{\"obs\":[");
            AppendFloat(builder, playerX);
            builder.Append(',');
            AppendFloat(builder, playerY);
            builder.Append(',');
            AppendFloat(builder, health);
            builder.Append("],\"reward\":0.0,\"done\":false,\"truncated\":false,\"info\":{\"step\":");
            builder.Append(m_stepCount.ToString(CultureInfo.InvariantCulture));
            builder.Append(",\"action\":");
            builder.Append(m_currentAction.ToString(CultureInfo.InvariantCulture));
            builder.Append("}}");
            return builder.ToString();
        }

        private static void AppendFloat(StringBuilder builder, float value)
        {
            if (float.IsNaN(value) || float.IsInfinity(value))
                value = 0f;
            builder.Append(value.ToString("R", CultureInfo.InvariantCulture));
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
