using System;
using System.Collections.Generic;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace PosVeFiscalBridge
{
    /// <summary>Fiscal/thermal operations behind the bridge HTTP endpoints.</summary>
    public class FiscalBridge
    {
        private static readonly object DeviceLock = new object();
        private readonly Dictionary<string, object> _config;
        private readonly JobStore _store;

        public FiscalBridge(Dictionary<string, object> config, JobStore store)
        {
            _config = config;
            _store = store;
        }

        public JobStore Store
        {
            get { return _store; }
        }

        private bool CfgBool(string key, bool fallback)
        {
            if (_config.ContainsKey(key))
            {
                return Json.Truthy(_config[key]);
            }
            return fallback;
        }

        private List<string> CfgStringList(string key)
        {
            List<string> items = new List<string>();
            List<object> raw = Json.AsArray(Json.Get(_config, key));
            if (raw != null)
            {
                foreach (object item in raw)
                {
                    if (item != null)
                    {
                        items.Add(Json.PyStr(item));
                    }
                }
            }
            return items;
        }

        public Dictionary<string, object> Submit(Dictionary<string, object> body)
        {
            // Serialize the entire submit/claim sequence. Without this lock,
            // two simultaneous requests with the same idempotency key can both
            // observe a queued job and transmit it after acquiring the device.
            lock (DeviceLock)
            {
                return SubmitLocked(body);
            }
        }

        private Dictionary<string, object> SubmitLocked(Dictionary<string, object> body)
        {
            if (body == null)
            {
                body = Json.NewObject();
            }
            string jobId = Json.StrOr(Json.Get(body, "job_id"), "").Trim();
            string operation = Json.AsString(Json.Get(body, "operation"));
            Dictionary<string, object> payload = Json.AsObject(Json.Get(body, "payload"));
            if (payload == null)
            {
                payload = Json.NewObject();
            }
            Dictionary<string, object> device = Json.AsObject(Json.Get(body, "device"));
            if (device == null)
            {
                device = Json.NewObject();
            }
            if (jobId.Length == 0 || jobId.Length > 160)
            {
                throw new BridgeException("Missing or invalid job_id.", true);
            }
            if (operation != "invoice" && operation != "thermal" &&
                operation != "report_x" && operation != "report_z")
            {
                throw new BridgeException("Unsupported operation.", true);
            }
            ValidateDevice(device, operation);
            ValidatePayload(operation, payload, device);

            Dictionary<string, object> hashInput = Json.NewObject();
            hashInput["operation"] = operation;
            hashInput["device"] = device;
            hashInput["payload"] = payload;
            string payloadHash = Sha256Hex(Json.Canonical(hashInput));

            bool created;
            Dictionary<string, object> record = _store.CreateOrGet(jobId, payloadHash, operation, out created);
            if (!created)
            {
                string state = Json.StrOr(Json.Get(record, "state"), "");
                if (state == "confirmed" || state == "accepted" || state == "unknown" ||
                    state == "sending" || state == "queued")
                {
                    return JobStore.Public(record);
                }
                if (state == "failed" && !Json.Truthy(Json.Get(record, "safe_to_retry")))
                {
                    return JobStore.Public(record);
                }
            }
            _store.Update(jobId, "sending", null, null, false);
            try
            {
                if (operation == "invoice" || operation == "report_z")
                {
                    string unresolvedJobId = _store.FindUnresolvedFiscalJob(jobId);
                    if (!string.IsNullOrEmpty(unresolvedJobId))
                    {
                        throw new BridgeException(
                            "Hay un trabajo fiscal sin resolver (" + unresolvedJobId +
                            "). No se enviará otra operación fiscal.",
                            true,
                            "failed");
                    }
                }
                if (CfgBool("simulation_mode", true))
                {
                    Dictionary<string, object> simulated = Simulate(operation, payload, device);
                    record = _store.Update(
                        jobId,
                        "failed",
                        simulated,
                        Json.AsString(Json.Get(simulated, "message")),
                        true);
                    return JobStore.Public(record);
                }
                Dictionary<string, object> result;
                string finalState;
                if (operation == "thermal")
                {
                    if (!CfgBool("allow_thermal_printing", false))
                    {
                        throw new BridgeException("Thermal printing is disabled in bridge configuration.", true);
                    }
                    result = PrintThermal(payload, device);
                    finalState = "accepted";
                }
                else
                {
                    if (!CfgBool("allow_fiscal_operations", false))
                    {
                        throw new BridgeException("Fiscal operations are disabled in bridge configuration.", true);
                    }
                    RunFiscal(operation, payload, device, jobId, out result, out finalState);
                }
                record = _store.Update(jobId, finalState, result, null, false);
            }
            catch (BridgeException error)
            {
                Dictionary<string, object> saved = _store.ResultData(jobId);
                saved["operation"] = operation;
                record = _store.Update(jobId, error.State, saved, error.Message, error.SafeToRetry);
            }
            catch (Exception error)
            {
                Dictionary<string, object> saved = _store.ResultData(jobId);
                saved["operation"] = operation;
                record = _store.Update(
                    jobId,
                    "unknown",
                    saved,
                    "Unexpected bridge error: " + error.Message,
                    false);
            }
            return JobStore.Public(record);
        }

        public Dictionary<string, object> Status(string jobId)
        {
            return JobStore.Public(_store.Get(jobId));
        }

        public Dictionary<string, object> CheckFiscalStatus(Dictionary<string, object> body)
        {
            if (body == null)
            {
                body = Json.NewObject();
            }
            Dictionary<string, object> device = Json.AsObject(Json.Get(body, "device"));
            if (device == null)
            {
                device = Json.NewObject();
            }
            ValidateDevice(device, "invoice");
            if (CfgBool("simulation_mode", true))
            {
                Dictionary<string, object> simulated = Json.NewObject();
                simulated["ok"] = false;
                simulated["simulation"] = true;
                simulated["message"] = "SIMULACIÓN: no se consultó el puerto COM.";
                return simulated;
            }
            lock (DeviceLock)
            {
                SerialConnection port;
                try
                {
                    port = new SerialConnection(device);
                }
                catch (Exception error)
                {
                    throw new BridgeException(
                        "No se pudo abrir " + Json.StrOr(Json.Get(device, "serial_port"), "") + ": " + error.Message,
                        true);
                }
                try
                {
                    try
                    {
                        byte status;
                        byte error;
                        ReadStatus(port, out status, out error);
                        if (status != 0x60 || error != 0x40)
                        {
                            Dictionary<string, object> unavailable = Json.NewObject();
                            unavailable["ok"] = false;
                            unavailable["simulation"] = false;
                            unavailable["sts1"] = "0x" + status.ToString("X2", CultureInfo.InvariantCulture);
                            unavailable["sts2"] = "0x" + error.ToString("X2", CultureInfo.InvariantCulture);
                            unavailable["message"] = "La impresora no está en estado fiscal disponible.";
                            return unavailable;
                        }
                        byte[] identity = ReadQuery(port, "SV");
                        string identityText = IdentityText(identity);
                        string expectedModel = Json.AsString(Json.Get(device, "model")) == "hka80" ? "Z7C" : "Z7A";
                        bool modelMatches = identityText.Contains(expectedModel);
                        bool countryMatches = identityText.Contains("VE");
                        Dictionary<string, object> ready = Json.NewObject();
                        ready["ok"] = modelMatches && countryMatches;
                        ready["simulation"] = false;
                        ready["sts1"] = "0x" + status.ToString("X2", CultureInfo.InvariantCulture);
                        ready["sts2"] = "0x" + error.ToString("X2", CultureInfo.InvariantCulture);
                        ready["identity"] = identityText;
                        ready["model_matches"] = modelMatches;
                        ready["country_matches"] = countryMatches;
                        ready["message"] = modelMatches && countryMatches
                            ? "Impresora TFHKA " + expectedModel + " de Venezuela lista."
                            : "El modelo/país leído con SV no coincide con el perfil configurado.";
                        return ready;
                    }
                    catch (Exception error)
                    {
                        throw new BridgeException("Fallo de consulta de estado: " + error.Message, true);
                    }
                }
                finally
                {
                    port.Close();
                }
            }
        }

        public Dictionary<string, object> ManualReconcile(
            string jobId, Dictionary<string, object> body)
        {
            string id = (jobId ?? "").Trim();
            if (id.Length == 0 || id.Length > 160)
            {
                throw new BridgeException("Missing or invalid job_id.", false);
            }
            if (body == null)
            {
                body = Json.NewObject();
            }
            string fiscalNumber = Json.StrOr(Json.Get(body, "fiscal_number"), "").Trim();
            string note = Json.StrOr(Json.Get(body, "note"), "").Trim();
            if (fiscalNumber.Length == 0 || fiscalNumber.Length > 20 ||
                !IsAllDigitsString(fiscalNumber))
            {
                throw new BridgeException("Invalid manually verified fiscal number.", false);
            }
            if (note.Length < 10 || note.Length > 2000)
            {
                throw new BridgeException("Manual evidence note must contain 10 to 2000 characters.", false);
            }

            lock (DeviceLock)
            {
                Dictionary<string, object> record = _store.Get(id);
                if (record == null)
                {
                    Dictionary<string, object> missing = Json.NewObject();
                    missing["job_id"] = id;
                    missing["state"] = "not_found";
                    missing["safe_to_retry"] = false;
                    return missing;
                }
                if (Json.StrOr(Json.Get(record, "operation"), "") != "invoice")
                {
                    throw new BridgeException("Manual receipt reconciliation only supports invoices.", false);
                }
                string state = Json.StrOr(Json.Get(record, "state"), "");
                Dictionary<string, object> saved = _store.ResultData(id);
                if (state == "confirmed")
                {
                    Dictionary<string, object> previous = Json.AsObject(Json.Get(saved, "manual_reconciliation"));
                    string storedNumber = Json.StrOr(Json.Get(saved, "fiscal_number"), "");
                    if (storedNumber == fiscalNumber && previous != null)
                    {
                        return JobStore.Public(record);
                    }
                    throw new BridgeException("The bridge job is already confirmed with a different result.", false);
                }
                if (state != "unknown")
                {
                    throw new BridgeException(
                        "Manual reconciliation requires an unknown invoice job.", false);
                }

                Dictionary<string, object> evidence = Json.NewObject();
                evidence["fiscal_number"] = fiscalNumber;
                evidence["note"] = note;
                evidence["reconciled_at"] = JobStore.UtcNow();
                evidence["device_serial"] = Json.StrOr(Json.Get(body, "device_serial"), "");
                evidence["reconciled_by"] = Json.StrOr(Json.Get(body, "reconciled_by"), "");
                saved["fiscal_number"] = fiscalNumber;
                saved["device_serial"] = evidence["device_serial"];
                saved["manual_reconciliation"] = evidence;
                saved["message"] = "Factura asociada manualmente con comprobante físico.";
                Dictionary<string, object> updated = _store.Update(
                    id,
                    "confirmed",
                    saved,
                    null,
                    false);
                return JobStore.Public(updated);
            }
        }

        public Dictionary<string, object> Reconcile(string jobId, Dictionary<string, object> body)
        {
            if (body == null)
            {
                body = Json.NewObject();
            }
            Dictionary<string, object> record = _store.Get(jobId);
            if (record == null)
            {
                Dictionary<string, object> missing = Json.NewObject();
                missing["job_id"] = jobId;
                missing["state"] = "not_found";
                // The bridge may have lost its queue after the device printed.
                // Absence from the local queue is not proof of non-transmission.
                missing["safe_to_retry"] = false;
                return missing;
            }
            string state = Json.StrOr(Json.Get(record, "state"), "");
            if (state == "confirmed" || state == "accepted" || state == "failed")
            {
                return JobStore.Public(record);
            }
            if (state == "queued")
            {
                // Submit holds DeviceLock from queued through sending/accepted.
                // Re-read under the lock so a concurrent thermal submit cannot
                // be overwritten as failed/retryable after it was accepted.
                lock (DeviceLock)
                {
                    record = _store.Get(jobId);
                    if (record == null)
                    {
                        return JobStore.Public(null);
                    }
                    state = Json.StrOr(Json.Get(record, "state"), "");
                    if (state == "queued")
                    {
                        record = _store.Update(
                            jobId,
                            "failed",
                            _store.ResultData(jobId),
                            "Job was queued but never started.",
                            true);
                    }
                    return JobStore.Public(record);
                }
            }
            string operation = Json.StrOr(Json.Get(record, "operation"), "");
            if (operation != "invoice" && operation != "report_z")
            {
                // X and thermal receipts have no reliable device-side result query.
                return JobStore.Public(record);
            }
            Dictionary<string, object> device = Json.AsObject(Json.Get(body, "device"));
            if (device == null)
            {
                device = Json.NewObject();
            }
            try
            {
                ValidateDevice(device, operation);
                if (!CfgBool("allow_fiscal_operations", false))
                {
                    throw new BridgeException("Fiscal operations are disabled in bridge configuration.", true);
                }
                lock (DeviceLock)
                {
                    // Another request may still be transmitting; reread the durable
                    // job once the exclusive device lock has been obtained.
                    record = _store.Get(jobId);
                    if (record == null)
                    {
                        return JobStore.Public(null);
                    }
                    state = Json.StrOr(Json.Get(record, "state"), "");
                    if (state == "confirmed" || state == "accepted" || state == "failed")
                    {
                        return JobStore.Public(record);
                    }
                    string otherUnresolvedJobId = _store.FindUnresolvedFiscalJob(jobId);
                    if (!string.IsNullOrEmpty(otherUnresolvedJobId))
                    {
                        Dictionary<string, object> blocked = _store.ResultData(jobId);
                        blocked["message"] =
                            "Hay otro trabajo fiscal sin resolver (" + otherUnresolvedJobId +
                            "). No se consultó S1 para evitar atribuir su número a este trabajo.";
                        return JobStore.Public(
                            _store.Update(
                                jobId,
                                "unknown",
                                blocked,
                                Json.AsString(Json.Get(blocked, "message")),
                                false));
                    }
                    Dictionary<string, object> saved = _store.ResultData(jobId);
                    Dictionary<string, object> before = Json.AsObject(Json.Get(saved, "before"));
                    if (before == null || before.Count == 0)
                    {
                        return JobStore.Public(record);
                    }
                    SerialConnection port = new SerialConnection(device);
                    try
                    {
                        WaitReady(port, 15);
                        Dictionary<string, object> after = ReadS1(port, Json.AsString(Json.Get(device, "model")));
                        bool confirmed = false;
                        if (operation == "invoice")
                        {
                            string oldNumber = Json.StrOr(Json.Get(before, "invoice_number"), "").Trim();
                            string newNumber = Json.StrOr(Json.Get(after, "invoice_number"), "").Trim();
                            // Require a valid positive before snapshot and an
                            // exact +1 advance. Never attribute a number that
                            // may belong to another job or a manual print.
                            confirmed = IsNextCounterConfirmed(oldNumber, newNumber, false);
                            if (confirmed)
                            {
                                saved["fiscal_number"] = newNumber;
                            }
                        }
                        else if (operation == "report_z")
                        {
                            object beforeRaw = Json.Get(before, "z_counter");
                            object afterRaw = Json.Get(after, "z_counter");
                            string oldZ = Json.Truthy(beforeRaw) ? Json.PyStr(beforeRaw) : "";
                            string newZ = Json.Truthy(afterRaw) ? Json.PyStr(afterRaw) : "";
                            confirmed = IsNextCounterConfirmed(oldZ, newZ, false);
                            if (confirmed)
                            {
                                saved["z_counter"] = Json.Get(after, "z_counter");
                            }
                        }
                        saved["after_reconcile"] = after;
                        saved["reconciled_at"] = JobStore.UtcNow();
                        saved["device_serial"] = Json.StrOr(Json.Get(device, "serial_number"), "");
                        if (confirmed)
                        {
                            saved["message"] = "La operación se confirmó al consultar S1.";
                            record = _store.Update(jobId, "confirmed", saved, null, false);
                        }
                        else
                        {
                            saved["message"] = "S1 todavía no confirma el documento. No se reenviará automáticamente.";
                            record = _store.Update(
                                jobId,
                                "unknown",
                                saved,
                                Json.AsString(Json.Get(saved, "message")),
                                false);
                        }
                        return JobStore.Public(record);
                    }
                    finally
                    {
                        port.Close();
                    }
                }
            }
            catch (Exception error)
            {
                return JobStore.Public(
                    _store.Update(
                        jobId,
                        "unknown",
                        _store.ResultData(jobId),
                        "Reconciliation failed: " + error.Message,
                        false));
            }
        }

        private void ValidateDevice(Dictionary<string, object> device, string operation)
        {
            string model = Json.AsString(Json.Get(device, "model"));
            if (operation != "thermal")
            {
                if (model != "hka80" && model != "hka112")
                {
                    throw new BridgeException("Unsupported TFHKA model.", true);
                }
                string port = Json.StrOr(Json.Get(device, "serial_port"), "").ToUpperInvariant();
                HashSet<string> allowed = new HashSet<string>(StringComparer.Ordinal);
                foreach (string item in CfgStringList("allowed_com_ports"))
                {
                    allowed.Add(item.ToUpperInvariant());
                }
                if (!port.StartsWith("COM", StringComparison.Ordinal) || !allowed.Contains(port))
                {
                    throw new BridgeException("COM port is not allow-listed in bridge config.", true);
                }
                if (Json.ToInt(Json.Get(device, "baudrate"), 0) != 9600)
                {
                    throw new BridgeException("TFHKA requires 9600 baud.", true);
                }
                if (Json.ToInt(Json.Get(device, "data_bits"), 0) != 8 ||
                    Json.ToInt(Json.Get(device, "stop_bits"), 0) != 1)
                {
                    throw new BridgeException("TFHKA requires 8 data bits and 1 stop bit.", true);
                }
                if (Json.AsString(Json.Get(device, "parity")) != "even")
                {
                    throw new BridgeException("TFHKA requires even parity.", true);
                }
            }
            else
            {
                string printer = Json.StrOr(Json.Get(device, "thermal_printer_name"), "").Trim();
                bool allowed = false;
                foreach (string item in CfgStringList("allowed_windows_printers"))
                {
                    if (string.Equals(item.Trim(), printer, StringComparison.OrdinalIgnoreCase))
                    {
                        allowed = true;
                        break;
                    }
                }
                if (printer.Length == 0 || !allowed)
                {
                    throw new BridgeException("Windows printer queue is not allow-listed.", true);
                }
            }
        }

        private static bool IsExactCommandList(object value, string expected)
        {
            List<object> list = Json.AsArray(value);
            if (list == null || list.Count != 1)
            {
                return false;
            }
            string command = Json.AsString(list[0]);
            return command != null && string.Equals(command, expected, StringComparison.Ordinal);
        }

        private static bool AllDigits(string text, int start, int count)
        {
            if (start < 0 || count < 0 || start + count > text.Length)
            {
                return false;
            }
            for (int i = start; i < start + count; i++)
            {
                char c = text[i];
                if (c < '0' || c > '9')
                {
                    return false;
                }
            }
            return true;
        }

        private static bool IsAllDigitsString(string text)
        {
            return text.Length > 0 && AllDigits(text, 0, text.Length);
        }

        private static int CountCharacter(string text, char target)
        {
            int count = 0;
            foreach (char c in text)
            {
                if (c == target)
                {
                    count++;
                }
            }
            return count;
        }

        private void ValidatePayload(
            string operation, Dictionary<string, object> payload, Dictionary<string, object> device)
        {
            if (operation == "report_x" && !IsExactCommandList(Json.Get(payload, "commands"), "I0X"))
            {
                throw new BridgeException("Reporte X only allows the I0X command.", true);
            }
            if (operation == "report_z" && !IsExactCommandList(Json.Get(payload, "commands"), "I0Z"))
            {
                throw new BridgeException("Reporte Z only allows the I0Z command.", true);
            }
            if (operation == "invoice")
            {
                List<object> commands = Json.AsArray(Json.Get(payload, "commands"));
                if (commands == null || commands.Count == 0 || commands.Count > 500)
                {
                    throw new BridgeException("Invalid fiscal command sequence.", true);
                }
                string model = Json.AsString(Json.Get(device, "model"));
                foreach (object rawCommand in commands)
                {
                    string command = Json.AsString(rawCommand);
                    if (command == null || command.Length == 0 || command.Length > 300)
                    {
                        throw new BridgeException("Invalid fiscal DATA command.", true);
                    }
                    foreach (char character in command)
                    {
                        if (character < 32 || character == 2 || character == 3)
                        {
                            throw new BridgeException("Control characters are not allowed in fiscal DATA.", true);
                        }
                    }
                    if (command.StartsWith("PJ", StringComparison.Ordinal) ||
                        command.StartsWith("PT", StringComparison.Ordinal) ||
                        command.StartsWith("PC", StringComparison.Ordinal))
                    {
                        throw new BridgeException("Programming commands are not allowed from POS.", true);
                    }
                    if (command == "199")
                    {
                        continue;
                    }
                    if (command.StartsWith("iR*", StringComparison.Ordinal) ||
                        command.StartsWith("iS*", StringComparison.Ordinal))
                    {
                        if (CountCharacter(command, '*') != 1 || command.Length > 43)
                        {
                            throw new BridgeException("Invalid customer fiscal field.", true);
                        }
                        continue;
                    }
                    char first = command[0];
                    if (first == ' ' || first == '!' || first == '"' || first == '#' || first == '$')
                    {
                        if (first == '$' && model != "hka80")
                        {
                            throw new BridgeException("Tasa 4 is not supported on HKA-112.", true);
                        }
                        string flag21 = Json.StrOr(Json.Get(device, "flag_21"), "02");
                        int priceWidth = flag21 == "30" ? 16 : 10;
                        int quantityWidth = flag21 == "30" ? 17 : 8;
                        string body = command.Substring(1);
                        if (body.Length < priceWidth + quantityWidth ||
                            !AllDigits(body, 0, priceWidth) ||
                            !AllDigits(body, priceWidth, quantityWidth))
                        {
                            throw new BridgeException("Invalid fiscal item format.", true);
                        }
                        continue;
                    }
                    if (first == '1' || first == '2')
                    {
                        if (command.Length < 3 || !AllDigits(command, 1, 2))
                        {
                            throw new BridgeException("Invalid TFHKA payment command.", true);
                        }
                        int code = int.Parse(
                            command.Substring(1, 2), NumberStyles.Integer, CultureInfo.InvariantCulture);
                        if (first == '1' && command.Length != 3)
                        {
                            throw new BridgeException("Invalid direct-payment command.", true);
                        }
                        if (first == '2' &&
                            (command.Length != 15 || !AllDigits(command, 3, command.Length - 3)))
                        {
                            throw new BridgeException("Invalid partial-payment command.", true);
                        }
                        if (code < 1 || code > 24)
                        {
                            throw new BridgeException("Invalid TFHKA payment code.", true);
                        }
                        if (model == "hka112" && code > 16)
                        {
                            throw new BridgeException("HKA-112 only supports payment codes 01–16.", true);
                        }
                        if (code >= 20 &&
                            (model != "hka80" ||
                             Json.StrOr(Json.Get(device, "flag_50_state"), "") != "01"))
                        {
                            throw new BridgeException("Foreign payment codes require HKA-80 Flag 50=01.", true);
                        }
                        continue;
                    }
                    throw new BridgeException("Fiscal DATA command is not allow-listed.", true);
                }
            }
            if (operation == "thermal")
            {
                List<object> lines = Json.AsArray(Json.Get(payload, "lines"));
                if (lines != null && lines.Count > 500)
                {
                    throw new BridgeException("Receipt has too many lines.", true);
                }
                int paperWidth = Json.ToInt(Json.Get(payload, "paper_width_mm"), 0);
                if (paperWidth != 58 && paperWidth != 80)
                {
                    throw new BridgeException("Thermal paper width must be 58 or 80 mm.", true);
                }
            }
        }

        private static Dictionary<string, object> Simulate(
            string operation, Dictionary<string, object> payload, Dictionary<string, object> device)
        {
            Dictionary<string, object> result = Json.NewObject();
            result["simulation"] = true;
            result["operation"] = operation;
            result["device_model"] = Json.Get(device, "model");
            List<object> commands = Json.AsArray(Json.Get(payload, "commands"));
            result["command_count"] = commands == null ? 0 : commands.Count;
            result["message"] = "SIMULACIÓN: no se abrió el puerto ni se imprimió.";
            return result;
        }

        private static string IdentityText(byte[] identity)
        {
            StringBuilder builder = new StringBuilder();
            foreach (byte value in identity)
            {
                if (value >= 32 && value <= 126)
                {
                    builder.Append(char.ToUpperInvariant((char)value));
                }
            }
            return builder.ToString();
        }

        private static byte[] ReadResponseFrame(SerialConnection port)
        {
            byte first = port.ReadByte("Timeout esperando trama de respuesta.");
            if (first != TfhkaProtocol.STX)
            {
                if (first == TfhkaProtocol.NAK)
                {
                    throw new DeviceRejectedException("La impresora respondió NAK.");
                }
                if (first == TfhkaProtocol.ACK)
                {
                    throw new DeviceRejectedException("La impresora respondió ACK cuando se esperaba una trama.");
                }
                throw new ProtocolException(
                    "Byte inicial inesperado: 0x" + first.ToString("X2", CultureInfo.InvariantCulture) + ".");
            }
            List<byte> data = new List<byte>();
            while (data.Count < 4096)
            {
                byte value = port.ReadByte("Timeout leyendo trama de respuesta.");
                if (value == TfhkaProtocol.ETX)
                {
                    byte lrc = port.ReadByte("Timeout leyendo LRC de respuesta.");
                    byte[] raw = new byte[1 + data.Count + 2];
                    raw[0] = TfhkaProtocol.STX;
                    data.CopyTo(raw, 1);
                    raw[raw.Length - 2] = TfhkaProtocol.ETX;
                    raw[raw.Length - 1] = lrc;
                    return TfhkaProtocol.ValidateFrame(raw);
                }
                data.Add(value);
            }
            throw new ProtocolException("Respuesta demasiado larga.");
        }

        private static void ReadStatus(SerialConnection port, out byte status, out byte error)
        {
            port.Write(new byte[] { TfhkaProtocol.ENQ });
            byte[] data = ReadResponseFrame(port);
            if (data.Length < 2)
            {
                throw new ProtocolException("La respuesta ENQ no contiene STS1/STS2.");
            }
            status = data[0];
            error = data[1];
        }

        private static byte[] ReadQuery(SerialConnection port, string command)
        {
            port.Write(TfhkaProtocol.Frame(command));
            byte[] data = ReadResponseFrame(port);
            port.Write(new byte[] { TfhkaProtocol.ACK });
            return data;
        }

        private static void WaitReady(SerialConnection port, int timeoutSeconds)
        {
            DateTime deadline = DateTime.UtcNow.AddSeconds(timeoutSeconds);
            bool hasLast = false;
            byte lastStatus = 0;
            byte lastError = 0;
            while (DateTime.UtcNow < deadline)
            {
                byte status;
                byte error;
                ReadStatus(port, out status, out error);
                hasLast = true;
                lastStatus = status;
                lastError = error;
                if (error != 0x40)
                {
                    throw new DeviceRejectedException(
                        "Error fiscal/mecánico STS2=0x" + error.ToString("X2", CultureInfo.InvariantCulture) + ".");
                }
                if (status == 0x40 || status == 0x41 || status == 0x42)
                {
                    throw new DeviceRejectedException("La impresora está en modo entrenamiento.");
                }
                if (status == 0x68)
                {
                    throw new DeviceRejectedException("La memoria fiscal está llena; no se puede emitir.");
                }
                if (status == 0x60)
                {
                    return;
                }
                Thread.Sleep(1000);
            }
            if (hasLast)
            {
                throw new DeviceTimeoutException(
                    "Impresora ocupada; último estado STS1=0x" +
                    lastStatus.ToString("X2", CultureInfo.InvariantCulture) + ".");
            }
            throw new DeviceTimeoutException("Timeout esperando que la impresora quede lista.");
        }

        private static string Quote(string text, int maxLength)
        {
            string value = text == null ? "" : text;
            if (value.Length > maxLength)
            {
                value = value.Substring(0, maxLength);
            }
            return "'" + value.Replace("'", "\\'") + "'";
        }

        private static void SendCommand(SerialConnection port, string command)
        {
            byte[] data = TfhkaProtocol.Cp850Encoding.GetBytes(command);
            foreach (byte value in data)
            {
                if (value == TfhkaProtocol.STX || value == TfhkaProtocol.ETX)
                {
                    throw new ProtocolException("El comando contiene bytes reservados.");
                }
            }
            byte[] packet = TfhkaProtocol.Frame(command, TfhkaProtocol.Cp850Encoding);
            port.Write(packet);
            byte response = port.ReadByte("Timeout esperando ACK para " + Quote(command, 8) + ".");
            if (response == TfhkaProtocol.ACK)
            {
                return;
            }
            if (response == TfhkaProtocol.NAK)
            {
                throw new DeviceRejectedException(
                    "Comando rechazado por la impresora: " + Quote(command, 12) + ".");
            }
            throw new ProtocolException(
                "Respuesta inesperada al comando: 0x" + response.ToString("X2", CultureInfo.InvariantCulture) + ".");
        }

        private static Dictionary<string, object> ReadS1(SerialConnection port, string model)
        {
            port.Write(TfhkaProtocol.Frame("S1"));
            byte[] data = ReadResponseFrame(port);
            // Acknowledge a valid status frame before issuing another command.
            port.Write(new byte[] { TfhkaProtocol.ACK });
            return ParseS1(data, model);
        }

        /// <summary>
        /// Parse the S1 response. The HKA-80 response observed on the station
        /// is an LF-delimited record: S100, totals, last invoice, several
        /// counters, RIF, serial, time and date. Keep the zero value for valid
        /// counters: it is the baseline needed to confirm the first invoice.
        /// HKA-112 retains the documented direct-protocol offsets until its
        /// response format is verified against hardware.
        /// </summary>
        public static Dictionary<string, object> ParseS1(byte[] data, string model)
        {
            if (data == null)
            {
                throw new ProtocolException("S1 response is empty.");
            }
            bool hka112 = string.Equals(model, "hka112", StringComparison.OrdinalIgnoreCase);
            string invoiceNumber;
            string zCounter;
            string nonFiscalNumber = "";
            if (!hka112)
            {
                string text = Encoding.ASCII.GetString(data);
                string[] lines = text.Replace("\r", "").Split('\n');
                int lineCount = lines.Length;
                while (lineCount > 0 && lines[lineCount - 1].Length == 0)
                {
                    lineCount--;
                }
                if (lineCount < 10 || !string.Equals(lines[0], "S100", StringComparison.Ordinal))
                {
                    throw new ProtocolException(
                        "HKA-80 S1 response does not match the observed LF-delimited layout.");
                }
                // Confirmed against HKA-80 firmware 02-02-06:
                // line 2 = last fiscal invoice (8 digits),
                // line 8 = last non-fiscal document (8 digits),
                // line 9 = Z counter (5 digits).
                invoiceNumber = ReadS1Digits(lines, 2, 8, "last invoice number");
                nonFiscalNumber = ReadS1Digits(lines, 8, 8, "non-fiscal document number");
                zCounter = ReadS1Digits(lines, 9, 5, "Z counter");
            }
            else
            {
                // Manual v8.5.0, table 45, HKA-112 direct-protocol offsets.
                const int invoiceStart = 23;
                const int invoiceLength = 8;
                const int zStart = 53;
                const int zLength = 4;
                int required = Math.Max(invoiceStart + invoiceLength + 1, zStart + zLength + 1);
                if (data.Length < required)
                {
                    throw new ProtocolException(
                        "S1 response is too short for HKA-112: " + data.Length + " bytes.");
                }
                invoiceNumber = ReadS1Digits(
                    TfhkaProtocol.DecodeAsciiIgnore(data, invoiceStart, invoiceLength),
                    invoiceLength,
                    "last invoice number");
                zCounter = ReadS1Digits(
                    TfhkaProtocol.DecodeAsciiIgnore(data, zStart, zLength),
                    zLength,
                    "Z counter");
            }

            Dictionary<string, object> result = Json.NewObject();
            result["invoice_number"] = invoiceNumber;
            result["non_fiscal_number"] = nonFiscalNumber;
            result["z_counter"] = zCounter;
            result["raw_length"] = data.Length;
            return result;
        }

        private static string ReadS1Digits(string[] lines, int lineIndex, int expectedLength, string label)
        {
            if (lineIndex < 0 || lineIndex >= lines.Length)
            {
                throw new ProtocolException("S1 is missing " + label + ".");
            }
            return ReadS1Digits(lines[lineIndex].Trim(), expectedLength, label);
        }

        private static string ReadS1Digits(string value, int expectedLength, string label)
        {
            string text = (value ?? "").Trim();
            if (text.Length != expectedLength || !IsAllDigitsString(text))
            {
                throw new ProtocolException("S1 contains an invalid " + label + ".");
            }
            return text;
        }

        private static string NormalizeS1Counter(string value)
        {
            string text = (value ?? "").Trim();
            if (!IsAllDigitsString(text))
            {
                throw new ProtocolException("S1 contains a non-numeric counter.");
            }
            return text;
        }

        /// <summary>
        /// True only when the counter advanced by exactly one document. This
        /// prevents attributing a number printed by another job or manually to
        /// this job. When <paramref name="allowZeroBefore"/> is false, the
        /// before snapshot must contain a positive, valid reading.
        /// </summary>
        public static bool IsNextCounterConfirmed(
            string beforeValue, string afterValue, bool allowZeroBefore)
        {
            string oldText = (beforeValue ?? "").Trim();
            string newText = (afterValue ?? "").Trim();
            long oldValue = 0;
            if (oldText.Length == 0 || !TryParseDigits(oldText, out oldValue))
            {
                if (!allowZeroBefore || oldText.Length != 0)
                {
                    return false;
                }
                oldValue = 0;
            }
            else if (!allowZeroBefore && oldValue == 0)
            {
                return false;
            }
            long newValue;
            if (newText.Length == 0 || !TryParseDigits(newText, out newValue))
            {
                return false;
            }
            return newValue > 0 && newValue == oldValue + 1;
        }

        private static bool TryParseDigits(string text, out long value)
        {
            value = 0;
            if (text.Length == 0 || !IsAllDigitsString(text))
            {
                return false;
            }
            return long.TryParse(
                text, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
        }

        private static int IntOr(Dictionary<string, object> map, string key, int fallback)
        {
            object raw = Json.Get(map, key);
            if (!Json.Truthy(raw))
            {
                return fallback;
            }
            return Json.ToInt(raw, fallback);
        }

        private static int Clamp(int value, int minimum, int maximum)
        {
            if (value < minimum)
            {
                return minimum;
            }
            if (value > maximum)
            {
                return maximum;
            }
            return value;
        }

        private void RunFiscal(
            string operation,
            Dictionary<string, object> payload,
            Dictionary<string, object> device,
            string jobId,
            out Dictionary<string, object> result,
            out string finalState)
        {
            result = null;
            finalState = null;
            List<object> commands = Json.AsArray(Json.Get(payload, "commands"));
            if (commands == null || commands.Count == 0)
            {
                throw new BridgeException("No fiscal commands were provided.", true);
            }
            string model = Json.AsString(Json.Get(device, "model"));
            string deviceSerial = Json.StrOr(Json.Get(device, "serial_number"), "");
            lock (DeviceLock)
            {
                SerialConnection port;
                try
                {
                    port = new SerialConnection(device);
                }
                catch (Exception error)
                {
                    throw new BridgeException(
                        "No se pudo abrir " + Json.StrOr(Json.Get(device, "serial_port"), "") + ": " + error.Message,
                        true);
                }
                bool bytesWritten = false;
                try
                {
                    WaitReady(port, 15);
                    byte[] identity = ReadQuery(port, "SV");
                    string identityText = IdentityText(identity);
                    string expectedModel = model == "hka80" ? "Z7C" : "Z7A";
                    if (!identityText.Contains(expectedModel) || !identityText.Contains("VE"))
                    {
                        throw new DeviceRejectedException(
                            "El modelo/país leído con SV no coincide con el perfil configurado.");
                    }
                    Dictionary<string, object> before = ReadS1(port, model);
                    Dictionary<string, object> sending = Json.NewObject();
                    sending["operation"] = operation;
                    sending["before"] = before;
                    _store.Update(jobId, "sending", sending, null, false);
                    foreach (object rawCommand in commands)
                    {
                        string command = Json.AsString(rawCommand);
                        // Once a frame is about to be written, an absent ACK is
                        // ambiguous and must never trigger an automatic replay.
                        bytesWritten = true;
                        try
                        {
                            SendCommand(port, command);
                        }
                        catch (DeviceRejectedException error)
                        {
                            throw new BridgeException(error.Message, false, "failed");
                        }
                        catch (ProtocolException error)
                        {
                            throw new BridgeException(error.Message, false, "unknown");
                        }
                    }

                    if (operation == "invoice")
                    {
                        WaitReady(port, 60);
                        Dictionary<string, object> after = ReadS1(port, model);
                        string afterInvoice = Json.StrOr(Json.Get(after, "invoice_number"), "");
                        if (afterInvoice.Length == 0)
                        {
                            throw new BridgeException(
                                "S1 no devolvió un número de factura válido.",
                                false,
                                "unknown");
                        }
                        string beforeInvoice = Json.StrOr(Json.Get(before, "invoice_number"), "");
                        if (!IsNextCounterConfirmed(beforeInvoice, afterInvoice, true))
                        {
                            throw new BridgeException(
                                "La impresora aceptó los comandos, pero S1 no confirmó el siguiente número de factura (antes: '" +
                                beforeInvoice + "', después: '" + afterInvoice + "').",
                                false,
                                "unknown");
                        }
                        result = Json.NewObject();
                        result["message"] = "Factura fiscal confirmada por cambio en S1.";
                        result["before"] = before;
                        result["after"] = after;
                        result["fiscal_number"] = afterInvoice;
                        result["device_serial"] = deviceSerial;
                        finalState = "confirmed";
                        return;
                    }

                    if (operation == "report_z")
                    {
                        int waitSeconds = Clamp(IntOr(payload, "wait_after_seconds", 20), 20, 60);
                        Thread.Sleep(waitSeconds * 1000);
                        WaitReady(port, 60);
                        Dictionary<string, object> after = ReadS1(port, model);
                        string afterZ = Json.StrOr(Json.Get(after, "z_counter"), "");
                        if (afterZ.Length == 0)
                        {
                            throw new BridgeException(
                                "S1 no devolvió un contador Z válido.",
                                false,
                                "unknown");
                        }
                        string beforeZ = "";
                        object beforeRaw = Json.Get(before, "z_counter");
                        if (Json.Truthy(beforeRaw))
                        {
                            beforeZ = Json.PyStr(beforeRaw);
                        }
                        if (!IsNextCounterConfirmed(beforeZ, afterZ, true))
                        {
                            throw new BridgeException(
                                "No se pudo confirmar el cierre Z comparando el contador S1 (antes: '" +
                                beforeZ + "', después: '" + afterZ + "').",
                                false,
                                "unknown");
                        }
                        result = Json.NewObject();
                        result["message"] = "Reporte Z confirmado por incremento del contador S1.";
                        result["before"] = before;
                        result["after"] = after;
                        result["z_counter"] = afterZ;
                        result["device_serial"] = deviceSerial;
                        finalState = "confirmed";
                        return;
                    }

                    if (operation == "report_x")
                    {
                        int waitSeconds = Clamp(IntOr(payload, "wait_after_seconds", 3), 3, 15);
                        Thread.Sleep(waitSeconds * 1000);
                        WaitReady(port, 30);
                        result = Json.NewObject();
                        result["message"] = "Reporte X aceptado; la impresora volvió al estado disponible.";
                        result["before"] = before;
                        result["device_serial"] = deviceSerial;
                        finalState = "accepted";
                        return;
                    }

                    throw new BridgeException("Unsupported fiscal operation.", true);
                }
                catch (BridgeException)
                {
                    throw;
                }
                catch (DeviceTimeoutException error)
                {
                    throw new BridgeException(
                        error.Message,
                        !bytesWritten,
                        bytesWritten ? "unknown" : "failed");
                }
                catch (Exception error)
                {
                    throw new BridgeException(
                        "Fallo de comunicación fiscal: " + error.Message,
                        !bytesWritten,
                        bytesWritten ? "unknown" : "failed");
                }
                finally
                {
                    port.Close();
                }
            }
        }

        private Dictionary<string, object> PrintThermal(
            Dictionary<string, object> payload, Dictionary<string, object> device)
        {
            byte[] raw;
            try
            {
                string imageBase64 = Json.StrOr(Json.Get(payload, "image_base64"), "").Trim();
                if (imageBase64.Length > 0)
                {
                    int paperWidth = Json.ToInt(Json.Get(payload, "paper_width_mm"), 80);
                    if (paperWidth == 0)
                    {
                        paperWidth = 80;
                    }
                    raw = EscPos.BuildRasterReceipt(
                        imageBase64,
                        paperWidth,
                        Json.Truthy(Json.Get(payload, "cut")));
                }
                else
                {
                    raw = EscPos.BuildReceipt(payload);
                }
            }
            catch (Exception error)
            {
                // Nothing was queued in the Windows spooler yet, so a retry is safe.
                throw new BridgeException(
                    "No se pudo preparar el ticket térmico: " + error.Message,
                    true,
                    "failed");
            }
            string printerName = Json.StrOr(Json.Get(device, "thermal_printer_name"), "");
            try
            {
                RawPrinter.SendRaw(printerName, raw);
            }
            catch (RawPrinterOpenException error)
            {
                throw new BridgeException(error.Message, true, "failed");
            }
            catch (Exception error)
            {
                throw new BridgeException(
                    "No se pudo enviar el ticket a la cola Windows: " + error.Message,
                    false,
                    "unknown");
            }
            Dictionary<string, object> result = Json.NewObject();
            result["message"] = "Trabajo enviado a la cola Xprinter de Windows.";
            result["printer_name"] = printerName;
            result["paper_width_mm"] = Json.Get(payload, "paper_width_mm");
            return result;
        }

        private static string Sha256Hex(string text)
        {
            using (SHA256 algorithm = SHA256.Create())
            {
                byte[] hash = algorithm.ComputeHash(new UTF8Encoding(false).GetBytes(text));
                StringBuilder builder = new StringBuilder(hash.Length * 2);
                foreach (byte value in hash)
                {
                    builder.Append(value.ToString("x2", CultureInfo.InvariantCulture));
                }
                return builder.ToString();
            }
        }
    }
}
