using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace PosVeFiscalBridge
{
    /// <summary>
    /// Built-in verification (no printer or COM access): protocol codec,
    /// ESC/POS receipt, simulation/idempotency, restart recovery, config rules
    /// and Unicode JSON handling. Run with --self-test.
    /// </summary>
    public static class SelfTest
    {
        private static int _passed;
        private static int _failed;

        public static int Run()
        {
            _passed = 0;
            _failed = 0;
            Check("protocol manual report frames", TestManualReportFrames);
            Check("response LRC validation", TestResponseLrcValidation);
            Check("report_x simulation is idempotent", TestReportXSimulatedIdempotent);
            Check("report command cannot be changed", TestReportCommandCannotChange);
            Check("hka112 rejects foreign payment code", TestHka112RejectsForeignPayment);
            Check("ticket has non-fiscal heading", TestTicketHeading);
            Check("thermal paper width validation", TestThermalPaperWidth);
            Check("device status simulation never opens COM", TestDeviceStatusSimulation);
            Check("restart recovery marks sending as unknown", TestRestartRecovery);
            Check("config validation rules", TestConfigRules);
            Check("unicode JSON and canonical hash input", TestUnicodeJson);
            Check("S1 direct-protocol offsets with real HKA-80 frame", TestS1DirectProtocolFrame);
            Check("S1 reconciliation requires exact next counter", TestS1ReconciliationRule);
            Check("unresolved fiscal job blocks another fiscal transmission", TestUnresolvedJobBlocksNewFiscalOperation);
            Check("manual receipt reconciliation clears only the audited bridge job", TestManualReceiptReconciliation);
            Check("missing bridge job is never marked safe to retry", TestMissingJobIsNotRetryable);
            Console.WriteLine("SELF-TEST " + (_failed == 0 ? "OK" : "FAILED") +
                              " (" + _passed + " ok, " + _failed + " fallos)");
            return _failed == 0 ? 0 : 1;
        }

        private static void Check(string name, Action test)
        {
            try
            {
                test();
                _passed++;
                Console.WriteLine("ok   " + name);
            }
            catch (Exception error)
            {
                _failed++;
                Console.WriteLine("FAIL " + name + ": " + error.Message);
            }
        }

        private static void Assert(bool condition, string message)
        {
            if (!condition)
            {
                throw new Exception(message);
            }
        }

        private static void AssertBytes(byte[] actual, byte[] expected, string message)
        {
            if (actual.Length != expected.Length)
            {
                throw new Exception(message + " (length " + actual.Length + " != " + expected.Length + ")");
            }
            for (int i = 0; i < actual.Length; i++)
            {
                if (actual[i] != expected[i])
                {
                    throw new Exception(message + " (byte " + i + ")");
                }
            }
        }

        private static void TestManualReportFrames()
        {
            AssertBytes(
                TfhkaProtocol.Frame("I0X"),
                new byte[] { 0x02, 0x49, 0x30, 0x58, 0x03, 0x22 },
                "I0X frame mismatch");
            AssertBytes(
                TfhkaProtocol.Frame("I0Z"),
                new byte[] { 0x02, 0x49, 0x30, 0x5A, 0x03, 0x20 },
                "I0Z frame mismatch");
        }

        private static void TestResponseLrcValidation()
        {
            byte[] data = new byte[] { 0x60, 0x40 };
            byte[] frame = new byte[] { TfhkaProtocol.STX, data[0], data[1], TfhkaProtocol.ETX, TfhkaProtocol.Lrc(data) };
            byte[] decoded = TfhkaProtocol.ValidateFrame(frame);
            AssertBytes(decoded, data, "valid frame not decoded");
            byte[] corrupted = new byte[frame.Length];
            Array.Copy(frame, corrupted, frame.Length);
            corrupted[corrupted.Length - 1] ^= 0x01;
            bool threw = false;
            try
            {
                TfhkaProtocol.ValidateFrame(corrupted);
            }
            catch (ProtocolException)
            {
                threw = true;
            }
            Assert(threw, "corrupted LRC was accepted");
        }

        private static Dictionary<string, object> TestConfig()
        {
            Dictionary<string, object> config = Json.NewObject();
            config["simulation_mode"] = true;
            config["allow_fiscal_operations"] = false;
            config["allow_thermal_printing"] = false;
            config["allowed_com_ports"] = new List<object>(new object[] { "COM1" });
            config["allowed_windows_printers"] = new List<object>(new object[] { "Xprinter" });
            return config;
        }

        private static Dictionary<string, object> TestDevice()
        {
            Dictionary<string, object> device = Json.NewObject();
            device["model"] = "hka80";
            device["serial_port"] = "COM1";
            device["baudrate"] = 9600;
            device["data_bits"] = 8;
            device["parity"] = "even";
            device["stop_bits"] = 1;
            device["flag_50_state"] = "00";
            return device;
        }

        private static Dictionary<string, object> SubmitBody(string jobId, string operation, Dictionary<string, object> device, Dictionary<string, object> payload)
        {
            Dictionary<string, object> body = Json.NewObject();
            body["job_id"] = jobId;
            body["operation"] = operation;
            body["device"] = device;
            body["payload"] = payload;
            return body;
        }

        private static void WithTempBridge(Action<FiscalBridge, string> action)
        {
            string directory = Path.Combine(Path.GetTempPath(), "posvebridge-test-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            try
            {
                JobStore store = new JobStore(Path.Combine(directory, "jobs.json"));
                FiscalBridge bridge = new FiscalBridge(TestConfig(), store);
                action(bridge, directory);
            }
            finally
            {
                try
                {
                    Directory.Delete(directory, true);
                }
                catch (Exception)
                {
                }
            }
        }

        private static void TestReportXSimulatedIdempotent()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> payload = Json.NewObject();
                payload["commands"] = new List<object>(new object[] { "I0X" });
                Dictionary<string, object> body = SubmitBody("test-report-x", "report_x", TestDevice(), payload);
                Dictionary<string, object> first = bridge.Submit(body);
                Dictionary<string, object> second = bridge.Submit(body);
                Assert((string)first["state"] == "failed", "first state is not failed");
                Dictionary<string, object> result = Json.AsObject(first["result"]);
                Assert(Json.Truthy(Json.Get(result, "simulation")), "simulation flag missing");
                Assert((string)first["job_id"] == (string)second["job_id"], "job_id changed");
                Assert((string)second["state"] == "failed", "second state is not failed");
                Assert(Json.Truthy(second["safe_to_retry"]), "second submit not safe_to_retry");
                Assert(File.Exists(Path.Combine(directory, "jobs.json")), "job store file was not created");
            });
        }

        private static void TestReportCommandCannotChange()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> payload = Json.NewObject();
                payload["commands"] = new List<object>(new object[] { "PJ5001" });
                bool threw = false;
                try
                {
                    bridge.Submit(SubmitBody("bad-report", "report_z", TestDevice(), payload));
                }
                catch (BridgeException)
                {
                    threw = true;
                }
                Assert(threw, "report_z accepted PJ5001");
            });
        }

        private static void TestHka112RejectsForeignPayment()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> device = TestDevice();
                device["model"] = "hka112";
                device["flag_50_state"] = "00";
                Dictionary<string, object> payload = Json.NewObject();
                payload["commands"] = new List<object>(new object[]
                {
                    "iR*J-123456789",
                    "iS*Cliente",
                    "!000000100000010000SKUProducto",
                    "122"
                });
                bool threw = false;
                try
                {
                    bridge.Submit(SubmitBody("bad-payment", "invoice", device, payload));
                }
                catch (BridgeException)
                {
                    threw = true;
                }
                Assert(threw, "HKA-112 accepted payment code 22");
            });
        }

        private static void TestTicketHeading()
        {
            Dictionary<string, object> payload = Json.NewObject();
            payload["paper_width_mm"] = 80;
            payload["heading"] = "RECIBO NO FISCAL";
            Dictionary<string, object> company = Json.NewObject();
            company["name"] = "Tienda";
            company["vat"] = "J-123";
            payload["company"] = company;
            payload["lines"] = new List<object>();
            payload["payments"] = new List<object>();
            payload["total_usd"] = "1.00";
            payload["total_ves"] = "50.00";
            payload["footer"] = new List<object>(new object[] { "DOCUMENTO NO FISCAL" });
            byte[] raw = EscPos.BuildReceipt(payload);
            string text = Encoding.GetEncoding(850).GetString(raw);
            Assert(text.Contains("RECIBO NO FISCAL"), "missing RECIBO NO FISCAL heading");
            Assert(text.Contains("DOCUMENTO NO FISCAL"), "missing footer");
        }

        private static void TestThermalPaperWidth()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> device = TestDevice();
                device["thermal_printer_name"] = "Xprinter";
                Dictionary<string, object> payload = Json.NewObject();
                payload["paper_width_mm"] = 70;
                payload["lines"] = new List<object>();
                bool threw = false;
                try
                {
                    bridge.Submit(SubmitBody("bad-width", "thermal", device, payload));
                }
                catch (BridgeException)
                {
                    threw = true;
                }
                Assert(threw, "thermal accepted 70mm paper");
            });
        }

        private static void TestDeviceStatusSimulation()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> body = Json.NewObject();
                body["device"] = TestDevice();
                Dictionary<string, object> result = bridge.CheckFiscalStatus(body);
                Assert(!Json.Truthy(result["ok"]), "simulation status reported ok");
                Assert(Json.Truthy(result["simulation"]), "simulation flag missing");
                Assert(Json.PyStr(result["message"]).ToLowerInvariant().Contains("no se consultó"),
                    "simulation message mismatch");
            });
        }

        private static void TestRestartRecovery()
        {
            string directory = Path.Combine(Path.GetTempPath(), "posvebridge-test-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            try
            {
                string path = Path.Combine(directory, "jobs.json");
                JobStore store = new JobStore(path);
                bool created;
                store.CreateOrGet("restart-job", "hash", "invoice", out created);
                Dictionary<string, object> result = Json.NewObject();
                result["operation"] = "invoice";
                Dictionary<string, object> before = Json.NewObject();
                before["invoice_number"] = "00000001";
                result["before"] = before;
                store.Update("restart-job", "sending", result, null, false);
                JobStore restarted = new JobStore(path);
                Dictionary<string, object> record = restarted.Get("restart-job");
                Assert((string)record["state"] == "unknown", "sending job not marked unknown after restart");
                Assert(!Json.Truthy(record["safe_to_retry"]), "recovered job is safe_to_retry");
                Assert(Json.PyStr(record["error"]).Contains("Bridge restarted"), "missing restart error");
                Dictionary<string, object> resultAfter = Json.AsObject(record["result"]);
                Assert(Json.AsObject(Json.Get(resultAfter, "before")) != null, "before snapshot lost");
            }
            finally
            {
                try
                {
                    Directory.Delete(directory, true);
                }
                catch (Exception)
                {
                }
            }
        }

        private static void TestConfigRules()
        {
            string directory = Path.Combine(Path.GetTempPath(), "posvebridge-cfg-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            try
            {
                string token = new string('x', 40);
                List<object> clients = new List<object>(new object[] { "192.168.0.244" });
                AssertConfig(directory, "missing-clients", "0.0.0.0", null, token, false);
                AssertConfig(directory, "public-host", "8.8.8.8", clients, token, false);
                AssertConfig(directory, "lan-ok", "0.0.0.0", clients, token, true);
                AssertConfig(directory, "station-ip", "192.168.0.50", clients, token, true);
                AssertConfig(directory, "loopback", "127.0.0.1", null, token, true);
                AssertConfig(directory, "placeholder", "127.0.0.1", null, BridgeConfig.DefaultTokenPlaceholder, false);
                AssertConfig(directory, "bad-client", "0.0.0.0", new List<object>(new object[] { "no-es-ip" }), token, false);
            }
            finally
            {
                try
                {
                    Directory.Delete(directory, true);
                }
                catch (Exception)
                {
                }
            }
        }

        private static void AssertConfig(string directory, string name, string host, List<object> clients, string token, bool expected)
        {
            Dictionary<string, object> config = Json.NewObject();
            config["host"] = host;
            config["port"] = 8765;
            config["token"] = token;
            if (clients != null)
            {
                config["allowed_clients"] = clients;
            }
            string path = Path.Combine(directory, name + ".json");
            File.WriteAllText(path, Json.Stringify(config), new UTF8Encoding(false));
            bool accepted = true;
            try
            {
                BridgeConfig.Load(path);
            }
            catch (ConfigException)
            {
                accepted = false;
            }
            Assert(accepted == expected, "config case '" + name + "' expected " + expected);
        }

        private static void TestUnicodeJson()
        {
            object parsed = Json.Parse("{\"b\":\"Artículo\",\"a\":[1,true,null,\"ñ\"]}");
            string canonical = Json.Canonical(parsed);
            Assert(canonical == "{\"a\":[1,true,null,\"ñ\"],\"b\":\"Artículo\"}",
                "canonical JSON mismatch: " + canonical);
            object roundTrip = Json.Parse(Json.Stringify(parsed));
            Assert(Json.Canonical(roundTrip) == canonical, "round trip changed JSON");
            AssertBytes(
                TfhkaProtocol.Frame("I0X"),
                TfhkaProtocol.Frame("I0X", TfhkaProtocol.Cp850Encoding),
                "default/CP850 frame mismatch");
        }

        private static void TestS1DirectProtocolFrame()
        {
            string[] fields = new string[]
            {
                "S100",
                "0000000009489537",
                "00000002",
                "00002",
                "00000000",
                "00000",
                "00000000",
                "00000",
                "00000027",
                "00022",
                "0000",
                "0001",
                "J-508986008",
                "Z7C7049780",
                "140713",
                "171226"
            };
            byte[] data = Encoding.ASCII.GetBytes(string.Join("\n", fields) + "\n");
            Dictionary<string, object> parsed = FiscalBridge.ParseS1(data, "hka80");
            Assert(Json.StrOr(Json.Get(parsed, "invoice_number"), "") == "00000002",
                "last invoice number was not parsed from the HKA-80 S1 record");
            Assert(Json.StrOr(Json.Get(parsed, "non_fiscal_number"), "") == "00000027",
                "non-fiscal document number was not parsed separately");
            Assert(Json.StrOr(Json.Get(parsed, "z_counter"), "") == "00022",
                "Z counter was not parsed from its full five-digit field");
            Assert(Json.ToInt(Json.Get(parsed, "raw_length"), 0) == data.Length,
                "raw S1 response length was not retained");

            byte[] crlfData = Encoding.ASCII.GetBytes(string.Join("\r\n", fields) + "\r\n");
            Dictionary<string, object> crlfParsed = FiscalBridge.ParseS1(crlfData, "hka80");
            Assert(Json.StrOr(Json.Get(crlfParsed, "invoice_number"), "") == "00000002",
                "CRLF-delimited HKA-80 S1 response was not parsed");
        }

        private static void TestS1ReconciliationRule()
        {
            Assert(FiscalBridge.IsNextCounterConfirmed("00000001", "00000002", false),
                "exact one-invoice increment was not accepted");
            Assert(!FiscalBridge.IsNextCounterConfirmed("", "00000002", false),
                "missing before snapshot was allowed to confirm an old job");
            Assert(!FiscalBridge.IsNextCounterConfirmed("00000000", "00000002", true),
                "two-invoice advance was incorrectly attributed to one job");
            Assert(FiscalBridge.IsNextCounterConfirmed("00000000", "00000001", true),
                "first invoice after an explicit zero baseline was not accepted");
        }

        private static void TestUnresolvedJobBlocksNewFiscalOperation()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                Dictionary<string, object> before = Json.NewObject();
                before["invoice_number"] = "00000001";
                Dictionary<string, object> saved = Json.NewObject();
                saved["operation"] = "invoice";
                saved["before"] = before;
                bool created;
                bridge.Store.CreateOrGet("old-unknown-invoice", "hash-old", "invoice", out created);
                bridge.Store.Update(
                    "old-unknown-invoice",
                    "unknown",
                    saved,
                    "Ambiguous fiscal result",
                    false);

                Dictionary<string, object> device = TestDevice();
                device["flag_21"] = "00";
                Dictionary<string, object> payload = Json.NewObject();
                payload["commands"] = new List<object>(new object[]
                {
                    "iR*J-123456789",
                    "iS*Cliente",
                    "!000000100000010000SKUProducto",
                    "201000000000100"
                });
                Dictionary<string, object> result = bridge.Submit(
                    SubmitBody("new-invoice", "invoice", device, payload));
                Assert(Json.StrOr(Json.Get(result, "state"), "") == "failed",
                    "new invoice was not blocked");
                Assert(Json.Truthy(Json.Get(result, "safe_to_retry")),
                    "blocked invoice should be retryable after resolving the old job");
                Assert(Json.StrOr(Json.Get(result, "error"), "").Contains("old-unknown-invoice"),
                    "blocking reason did not identify unresolved job");
            });
        }

        private static void TestMissingJobIsNotRetryable()
        {
            Dictionary<string, object> missing = JobStore.Public(null);
            Assert(Json.StrOr(Json.Get(missing, "state"), "") == "not_found",
                "missing job state mismatch");
            Assert(!Json.Truthy(Json.Get(missing, "safe_to_retry")),
                "missing job was incorrectly marked safe to retry");
        }

        private static void TestManualReceiptReconciliation()
        {
            WithTempBridge(delegate(FiscalBridge bridge, string directory)
            {
                bool created;
                bridge.Store.CreateOrGet("manual-invoice", "hash", "invoice", out created);
                Dictionary<string, object> saved = Json.NewObject();
                saved["operation"] = "invoice";
                Dictionary<string, object> before = Json.NewObject();
                before["invoice_number"] = "";
                saved["before"] = before;
                bridge.Store.Update("manual-invoice", "unknown", saved, "Ambiguous", false);

                Dictionary<string, object> request = Json.NewObject();
                request["fiscal_number"] = "00000002";
                request["note"] = "Comprobante físico verificado por gerente.";
                request["device_serial"] = "Z7C7049780";
                request["reconciled_by"] = "Administrador fiscal";
                Dictionary<string, object> result = bridge.ManualReconcile("manual-invoice", request);
                Assert(Json.StrOr(Json.Get(result, "state"), "") == "confirmed",
                    "manual reconciliation did not confirm the job");
                Assert(Json.StrOr(Json.Get(result, "fiscal_number"), "") == "00000002",
                    "manual fiscal number was not stored");
                Assert(!Json.Truthy(Json.Get(result, "safe_to_retry")),
                    "manually reconciled job became retryable");
                Assert(bridge.Store.FindUnresolvedFiscalJob(null) == null,
                    "manual reconciliation did not clear the resolved queue blocker");
            });
        }
    }
}
