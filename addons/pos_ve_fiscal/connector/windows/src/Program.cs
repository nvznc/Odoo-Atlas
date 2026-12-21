using System;
using System.Collections.Generic;
using System.IO;
using System.ServiceProcess;
using System.Text;
using System.Threading;

namespace PosVeFiscalBridge
{
    public sealed class BridgeHost : IDisposable
    {
        private readonly Dictionary<string, object> _config;
        private readonly JobStore _store;
        private readonly FiscalBridge _bridge;
        private readonly HttpServer _server;
        private readonly string _configPath;

        private BridgeHost(string configPath, Dictionary<string, object> config)
        {
            _configPath = configPath;
            _config = config;
            string database = Json.StrOr(Json.Get(config, "database"), "bridge_jobs.sqlite3");
            string configDirectory = Path.GetDirectoryName(configPath);
            if (string.IsNullOrEmpty(configDirectory))
            {
                configDirectory = AppDomain.CurrentDomain.BaseDirectory;
            }
            if (!Path.IsPathRooted(database))
            {
                database = Path.Combine(configDirectory, database);
            }
            if (database.EndsWith(".sqlite3", StringComparison.OrdinalIgnoreCase))
            {
                // The native bridge stores the queue as JSON; do not touch an old
                // SQLite database left by the Python bridge.
                database = Path.ChangeExtension(database, ".json");
            }
            _store = new JobStore(database);
            _bridge = new FiscalBridge(config, _store);
            _server = new HttpServer(config, _bridge);
        }

        public static BridgeHost Create(string configPath)
        {
            Dictionary<string, object> config = BridgeConfig.Load(configPath);
            return new BridgeHost(configPath, config);
        }

        public void Start()
        {
            _server.Start();
            string host = Json.StrOr(Json.Get(_config, "host"), "127.0.0.1");
            bool simulation = true;
            if (_config.ContainsKey("simulation_mode"))
            {
                simulation = Json.Truthy(_config["simulation_mode"]);
            }
            string allowedText = AllowedClientsText();
            Log.Write(
                "TFHKA bridge listening on " + host + ":" + _server.Port.ToString() +
                "; allowed_clients=" + allowedText +
                "; simulation_mode=" + (simulation ? "True" : "False"));
            Log.Write("Job store: " + _store.PathOnDisk);
        }

        private string AllowedClientsText()
        {
            List<object> raw = Json.AsArray(Json.Get(_config, "allowed_clients"));
            List<string> items = new List<string>();
            if (raw != null)
            {
                foreach (object item in raw)
                {
                    string value = Json.PyStr(item).Trim();
                    if (value.Length > 0)
                    {
                        items.Add("'" + value.Replace("'", "\\'") + "'");
                    }
                }
            }
            if (items.Count == 0)
            {
                items.Add("'127.0.0.1'");
            }
            return "[" + string.Join(", ", items.ToArray()) + "]";
        }

        public void Stop()
        {
            _server.Stop();
        }

        public void Dispose()
        {
            try
            {
                _server.Stop();
            }
            catch (Exception)
            {
            }
        }
    }

    public sealed class BridgeWindowsService : ServiceBase
    {
        private readonly string _configPath;
        private BridgeHost _host;

        public BridgeWindowsService(string configPath)
        {
            _configPath = configPath;
            ServiceName = "OdooVeFiscalBridge";
            CanStop = true;
            CanShutdown = true;
            AutoLog = true;
        }

        protected override void OnStart(string[] args)
        {
            string directory = Path.GetDirectoryName(_configPath);
            if (string.IsNullOrEmpty(directory))
            {
                directory = AppDomain.CurrentDomain.BaseDirectory;
            }
            Log.InitFile(Path.Combine(directory, "bridge.log"));
            try
            {
                _host = BridgeHost.Create(_configPath);
                _host.Start();
                Log.Write("Service started.");
            }
            catch (Exception error)
            {
                Log.Write("ERROR starting service: " + error.Message);
                throw;
            }
        }

        protected override void OnStop()
        {
            try
            {
                if (_host != null)
                {
                    _host.Stop();
                    _host.Dispose();
                    _host = null;
                }
                Log.Write("Service stopped.");
            }
            catch (Exception error)
            {
                Log.Write("ERROR stopping service: " + error.Message);
            }
        }
    }

    public static class Program
    {
        public static int Main(string[] args)
        {
            string configArgument = null;
            bool serviceMode = false;
            bool selfTest = false;
            bool showVersion = false;
            for (int i = 0; i < args.Length; i++)
            {
                string argument = args[i];
                if (argument == "--config" && i + 1 < args.Length)
                {
                    configArgument = args[++i];
                }
                else if (argument == "--service")
                {
                    serviceMode = true;
                }
                else if (argument == "--self-test")
                {
                    selfTest = true;
                }
                else if (argument == "--version")
                {
                    showVersion = true;
                }
                else if (argument == "--help" || argument == "-h" || argument == "/?")
                {
                    PrintHelp();
                    return 0;
                }
            }
            if (showVersion)
            {
                Console.WriteLine("OdooVEFiscalBridge 1.0 (native C# / .NET Framework 4.8)");
                return 0;
            }
            if (selfTest)
            {
                return SelfTest.Run();
            }
            string configPath = configArgument;
            if (string.IsNullOrEmpty(configPath))
            {
                configPath = Environment.GetEnvironmentVariable("ODOO_VE_FISCAL_CONFIG");
            }
            if (string.IsNullOrEmpty(configPath))
            {
                configPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "config.json");
            }
            configPath = Path.GetFullPath(configPath);
            if (serviceMode)
            {
                ServiceBase.Run(new BridgeWindowsService(configPath));
                return 0;
            }
            Log.InitConsole();
            try
            {
                using (BridgeHost host = BridgeHost.Create(configPath))
                {
                    host.Start();
                    ManualResetEvent stopEvent = new ManualResetEvent(false);
                    Console.CancelKeyPress += delegate(object sender, ConsoleCancelEventArgs eventArgs)
                    {
                        eventArgs.Cancel = true;
                        stopEvent.Set();
                    };
                    AppDomain.CurrentDomain.ProcessExit += delegate(object sender, EventArgs eventArgs)
                    {
                        stopEvent.Set();
                    };
                    stopEvent.WaitOne();
                    Log.Write("Stopping bridge.");
                    host.Stop();
                }
            }
            catch (Exception error)
            {
                Console.Error.WriteLine("ERROR: " + error.Message);
                return 1;
            }
            return 0;
        }

        private static void PrintHelp()
        {
            Console.WriteLine("OdooVEFiscalBridge - puente fiscal POS Venezuela (TFHKA / Xprinter)");
            Console.WriteLine();
            Console.WriteLine("Uso:");
            Console.WriteLine("  PosVeFiscalBridge.exe [--config <ruta\\config.json>]");
            Console.WriteLine("  PosVeFiscalBridge.exe --service [--config <ruta\\config.json>]");
            Console.WriteLine("  PosVeFiscalBridge.exe --self-test");
            Console.WriteLine("  PosVeFiscalBridge.exe --version");
            Console.WriteLine();
            Console.WriteLine("Sin --config usa ODOO_VE_FISCAL_CONFIG o config.json junto al ejecutable.");
        }
    }
}
