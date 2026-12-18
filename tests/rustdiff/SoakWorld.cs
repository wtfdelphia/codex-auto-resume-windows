// The 24-hour soak's stand-in for the Codex app and its engine (tests/rustdiff/soak.py). One program, compiled by csc
// (C# 5) into a scratch folder and copied under two names; which one it is comes from its own file name:
//
//   codex.exe    the engine, at %LOCALAPPDATA%\OpenAI\Codex\bin\<hex>\codex.exe (the official, content-addressed place):
//                  --version, queue --help, queue --thread T --message=M (a request file for the driver, then the
//                  receipt Codex prints), app-server --stdio (initialize, account/rateLimits/read, thread/queue/delete)
//                  and `serve`, the app's own server: it holds the Codex home's queue and state databases open and the
//                  writer lock of every conversation in loaded.txt, which is what the watcher's pairing and its
//                  "is this conversation loaded" look ask the Restart Manager about.
//   ChatGPT.exe  the app's main, at <ProgramW6432>\WindowsApps\OpenAI.Codex_<ver>_x64__<publisher>\app\ChatGPT.exe
//                  (the soak points ProgramW6432 at its scratch tree): it starts `codex.exe serve` as its child and
//                  runs until it is ended.
//
// It reads and writes nothing outside the scratch world named in soakworld.json (beside the program) and the Codex
// home in CODEX_HOME; it starts no process but the server (CREATE_NO_WINDOW, no shell), opens no network port and
// shows no window. The database rows are the driver's (Python's sqlite3): this program has no SQLite.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;

namespace SoakWorld
{
    internal static class Program
    {
        private static string folder;
        private static Dictionary<string, string> config = new Dictionary<string, string>();

        private static int Main(string[] args)
        {
            string image = System.Reflection.Assembly.GetEntryAssembly().Location;
            folder = Path.GetDirectoryName(image);
            LoadConfig();
            string name = Path.GetFileName(image).ToLowerInvariant();
            try
            {
                return name == "chatgpt.exe" ? RunApp() : Engine(args);
            }
            catch (Exception exc)
            {
                Log("failed: " + exc.GetType().Name);
                return 70;
            }
        }

        // ------------------------------------------------------------------ the config, one `key=value` per line
        private static void LoadConfig()
        {
            string path = Path.Combine(folder, "soakworld.txt");
            if (!File.Exists(path)) return;
            foreach (string line in File.ReadAllLines(path, Encoding.UTF8))
            {
                int at = line.IndexOf('=');
                if (at > 0) config[line.Substring(0, at).Trim()] = line.Substring(at + 1).Trim();
            }
        }

        private static string Setting(string key, string fallback)
        {
            string value;
            return config.TryGetValue(key, out value) ? value : fallback;
        }

        private static void Log(string text)
        {
            try
            {
                File.AppendAllText(Path.Combine(folder, "soakworld.log"),
                    DateTime.UtcNow.ToString("o") + " " + Process.GetCurrentProcess().Id + " " + text + "\r\n");
            }
            catch (Exception) { }
        }

        // ------------------------------------------------------------------ the app's main
        private static int RunApp()
        {
            string engine = Setting("engine", null);
            string world = Setting("world", folder);
            if (engine == null) return 71;
            var start = new ProcessStartInfo(engine, "serve");
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardInput = false;
            Process server = Process.Start(start);
            File.WriteAllText(Path.Combine(world, "server.pid"), server.Id.ToString());
            Log("app main up; server " + server.Id);
            while (!server.WaitForExit(1000))
            {
                if (File.Exists(Path.Combine(world, "app.stop"))) break;
            }
            try { if (!server.HasExited) server.Kill(); } catch (Exception) { }
            return 0;
        }

        // ------------------------------------------------------------------ the engine
        private static int Engine(string[] args)
        {
            var rest = new List<string>();
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "-c") { i++; continue; }
                rest.Add(args[i]);
            }
            if (rest.Count == 0) return 2;
            if (rest[0] == "--version")
            {
                Console.Out.Write("codex-cli " + Setting("version", "0.153.4") + "\n");
                return 0;
            }
            if (rest[0] == "serve") return Serve();
            if (rest[0] == "queue")
            {
                if (rest.Count > 1 && rest[1] == "--help")
                {
                    Console.Out.Write("Usage: codex queue --thread <THREAD> --message <MESSAGE>\n\nOptions:\n"
                        + "  --thread <THREAD>    the conversation\n  --message <MESSAGE>  the text to queue\n");
                    return 0;
                }
                return Queue(rest);
            }
            if (rest[0] == "app-server") return AppServer();
            return 2;
        }

        private static string Outbox()
        {
            string path = Setting("outbox", Path.Combine(folder, "outbox"));
            Directory.CreateDirectory(path);
            return path;
        }

        /// `queue --thread T --message=M`: a request for the driver, which is Codex's queue; then the receipt line.
        private static int Queue(List<string> rest)
        {
            string thread = null, message = null;
            for (int i = 1; i < rest.Count; i++)
            {
                if (rest[i] == "--thread" && i + 1 < rest.Count) thread = rest[++i];
                else if (rest[i].StartsWith("--message=")) message = rest[i].Substring(10);
                else if (rest[i] == "--message" && i + 1 < rest.Count) message = rest[++i];
            }
            if (thread == null || message == null) return 2;
            string id = Guid.NewGuid().ToString();
            string box = Outbox();
            // The message first (UTF-8, no byte-order mark), then the request that names it: the driver is Codex's queue.
            File.WriteAllText(Path.Combine(box, id + ".msg"), message, new UTF8Encoding(false));
            File.WriteAllText(Path.Combine(box, id + ".req"),
                "{\"op\":\"queue\",\"id\":\"" + id + "\",\"thread\":\"" + thread + "\"}", new UTF8Encoding(false));
            string answer = WaitAck(box, id, 20);
            if (answer == null) return 1;
            if (answer.StartsWith("exit:")) return int.Parse(answer.Substring(5));
            Console.Out.Write("Queued message " + id + " for thread " + thread + ".\n");
            return 0;
        }

        private static string WaitAck(string box, string id, int seconds)
        {
            string path = Path.Combine(box, id + ".ack");
            DateTime until = DateTime.UtcNow.AddSeconds(seconds);
            while (DateTime.UtcNow < until)
            {
                if (File.Exists(path))
                {
                    for (int i = 0; i < 20; i++)
                    {
                        try { return File.ReadAllText(path, Encoding.UTF8).Trim(); }
                        catch (IOException) { Thread.Sleep(25); }
                    }
                }
                Thread.Sleep(50);
            }
            return null;
        }

        /// The app server's JSON-RPC over stdio, as much of it as the watcher's finite helper speaks.
        private static int AppServer()
        {
            string line;
#if ADVANCED
            // thread/queue/add carries the continuation's own words: UTF-8, whatever this PC's console code page is.
            TextReader asked = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
#else
            TextReader asked = Console.In;
#endif
            while ((line = asked.ReadLine()) != null)
            {
                string method = Field(line, "method");
                string id = RawField(line, "id");
                if (method == null || id == null) continue;
                string result;
                if (method == "initialize")
                {
                    result = "{\"codexHome\":" + Quote(Environment.GetEnvironmentVariable("CODEX_HOME"))
                        + ",\"platformOs\":\"windows\",\"userAgent\":\"soak\"}";
                }
                else if (method == "account/rateLimits/read")
                {
                    string usage = Path.Combine(Setting("world", folder), "usage.json");
                    result = File.Exists(usage) ? File.ReadAllText(usage, Encoding.UTF8).Trim() : "{}";
                }
                else if (method == "thread/queue/delete")
                {
                    string queued = Field(line, "queuedSubmissionId") ?? "";
                    string box = Outbox();
                    string key = Guid.NewGuid().ToString();
                    File.WriteAllText(Path.Combine(box, key + ".req"),
                        "{\"op\":\"delete\",\"id\":\"" + key + "\",\"queued\":\"" + queued + "\"}", new UTF8Encoding(false));
                    string answer = WaitAck(box, key, 20);
                    result = "{\"deleted\":" + (answer == "deleted" ? "true" : "false") + "}";
                }
#if ADVANCED
                // soak.py --edition advanced alone compiles this in: the advanced edition's marker-free continuation queues
                // its message here, under a client id of its own. The driver, which is Codex's queue, reads the request.
                else if (method == "thread/queue/add")
                {
                    string box = Outbox();
                    string key = Guid.NewGuid().ToString();
                    File.WriteAllText(Path.Combine(box, key + ".msg"), line, new UTF8Encoding(false));
                    File.WriteAllText(Path.Combine(box, key + ".req"), "{\"op\":\"add\",\"id\":\"" + key + "\"}", new UTF8Encoding(false));
                    if (WaitAck(box, key, 20) != "ok")
                    {
                        Console.Out.Write("{\"id\":" + id + ",\"error\":{\"code\":-32603,\"message\":\"refused\"}}\n");
                        Console.Out.Flush();
                        continue;
                    }
                    result = "{\"queuedSubmissionId\":\"" + key + "\"}";
                }
#endif
                else
                {
                    Console.Out.Write("{\"id\":" + id + ",\"error\":{\"code\":-32601,\"message\":\"unknown\"}}\n");
                    Console.Out.Flush();
                    continue;
                }
                Console.Out.Write("{\"id\":" + id + ",\"result\":" + result + "}\n");
                Console.Out.Flush();
            }
            return 0;
        }

        // A deliberately small reader: the helper's requests are one-line objects with a method and an id.
        private static string Field(string json, string name)
        {
            int at = json.IndexOf("\"" + name + "\"", StringComparison.Ordinal);
            if (at < 0) return null;
            int colon = json.IndexOf(':', at);
            int open = json.IndexOf('"', colon + 1);
            if (colon < 0 || open < 0) return null;
            int close = json.IndexOf('"', open + 1);
            return close < 0 ? null : json.Substring(open + 1, close - open - 1);
        }

        private static string RawField(string json, string name)
        {
            int at = json.IndexOf("\"" + name + "\"", StringComparison.Ordinal);
            if (at < 0) return null;
            int colon = json.IndexOf(':', at);
            if (colon < 0) return null;
            int end = colon + 1;
            while (end < json.Length && json[end] != ',' && json[end] != '}') end++;
            return json.Substring(colon + 1, end - colon - 1).Trim();
        }

        private static string Quote(string text)
        {
            return "\"" + (text ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
        }

        // ------------------------------------------------------------------ the app's server
        /// Holds the home's queue and state databases open and the writer lock of every conversation in loaded.txt.
        private static int Serve()
        {
            string home = Environment.GetEnvironmentVariable("CODEX_HOME");
            string world = Setting("world", folder);
            var databases = new List<FileStream>();
            foreach (string pattern in new[] { "queue_*.sqlite", "state_*.sqlite" })
            {
                string newest = null;
                foreach (string path in Directory.GetFiles(home, pattern))
                {
                    if (newest == null || string.CompareOrdinal(path, newest) > 0) newest = path;
                }
                if (newest != null)
                    databases.Add(new FileStream(newest, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete));
            }
            string locks = Path.Combine(home, "thread-writer-locks");
            Directory.CreateDirectory(locks);
            var held = new Dictionary<string, FileStream>();
            Log("server up; holds " + databases.Count + " databases");
            while (!File.Exists(Path.Combine(world, "app.stop")))
            {
                var wanted = new HashSet<string>();
                string list = Path.Combine(world, "loaded.txt");
                if (File.Exists(list))
                {
                    try
                    {
                        foreach (string each in File.ReadAllLines(list)) if (each.Trim().Length == 36) wanted.Add(each.Trim());
                    }
                    catch (IOException) { }
                }
                foreach (string thread in wanted)
                {
                    if (held.ContainsKey(thread)) continue;
                    try
                    {
                        held[thread] = new FileStream(Path.Combine(locks, thread + ".lock"), FileMode.OpenOrCreate,
                            FileAccess.ReadWrite, FileShare.ReadWrite | FileShare.Delete);
                    }
                    catch (IOException) { }
                }
                foreach (string thread in new List<string>(held.Keys))
                {
                    if (wanted.Contains(thread)) continue;
                    held[thread].Dispose();
                    held.Remove(thread);
                    try { File.Delete(Path.Combine(locks, thread + ".lock")); } catch (IOException) { }
                }
                Thread.Sleep(200);
            }
            return 0;
        }
    }
}
