using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace PosVeFiscalBridge
{
    public class BridgeException : Exception
    {
        public bool SafeToRetry { get; private set; }
        public string State { get; private set; }

        public BridgeException(string message, bool safeToRetry, string state)
            : base(message)
        {
            SafeToRetry = safeToRetry;
            State = state;
        }

        public BridgeException(string message, bool safeToRetry)
            : this(message, safeToRetry, "failed") { }
    }

    /// <summary>
    /// Durable idempotency queue stored as a JSON document next to config.json.
    /// Every mutation is written atomically (temp file + fsync + replace) before
    /// it becomes visible, so a restart cannot replay an ambiguous job.
    /// </summary>
    public class JobStore
    {
        private readonly object _lock = new object();
        private readonly string _path;
        private Dictionary<string, Dictionary<string, object>> _jobs;

        public JobStore(string path)
        {
            _path = Path.GetFullPath(path);
            _jobs = new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
            string directory = Path.GetDirectoryName(_path);
            if (!string.IsNullOrEmpty(directory))
            {
                Directory.CreateDirectory(directory);
            }
            if (File.Exists(_path))
            {
                Load();
            }
            RecoverInterruptedJobs();
        }

        public string PathOnDisk
        {
            get { return _path; }
        }

        public static string UtcNow()
        {
            return DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'+00:00'", CultureInfo.InvariantCulture);
        }

        private void Load()
        {
            string text = File.ReadAllText(_path, new UTF8Encoding(false));
            object parsed;
            try
            {
                parsed = Json.Parse(text);
            }
            catch (JsonParseException error)
            {
                throw new InvalidOperationException(
                    "No se pudo leer la cola de trabajos '" + _path + "': " + error.Message);
            }
            Dictionary<string, object> root = Json.AsObject(parsed);
            if (root == null)
            {
                throw new InvalidOperationException("Formato invalido de la cola de trabajos: " + _path);
            }
            Dictionary<string, object> jobs = Json.AsObject(Json.Get(root, "jobs"));
            if (jobs == null)
            {
                throw new InvalidOperationException("Formato invalido de la cola de trabajos: " + _path);
            }
            Dictionary<string, Dictionary<string, object>> loaded =
                new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, object> pair in jobs)
            {
                Dictionary<string, object> record = Json.AsObject(pair.Value);
                if (record == null)
                {
                    throw new InvalidOperationException("Registro de trabajo invalido en " + _path);
                }
                Dictionary<string, object> normalized = Normalize(record, pair.Key);
                loaded[(string)normalized["job_id"]] = normalized;
            }
            _jobs = loaded;
        }

        private static Dictionary<string, object> Normalize(Dictionary<string, object> record, string key)
        {
            Dictionary<string, object> result = Json.NewObject();
            string jobId = Json.StrOr(Json.Get(record, "job_id"), key);
            result["job_id"] = jobId;
            result["payload_hash"] = Json.StrOr(Json.Get(record, "payload_hash"), "");
            result["operation"] = Json.StrOr(Json.Get(record, "operation"), "");
            result["state"] = Json.StrOr(Json.Get(record, "state"), "unknown");
            object storedResult = Json.Get(record, "result");
            Dictionary<string, object> resultObject = Json.AsObject(storedResult);
            result["result"] = resultObject == null ? null : Json.CloneObject(resultObject);
            object error = Json.Get(record, "error");
            result["error"] = error == null ? null : Json.PyStr(error);
            result["safe_to_retry"] = Json.Truthy(Json.Get(record, "safe_to_retry"));
            result["created_at"] = Json.StrOr(Json.Get(record, "created_at"), "");
            result["updated_at"] = Json.StrOr(Json.Get(record, "updated_at"), "");
            return result;
        }

        private void RecoverInterruptedJobs()
        {
            lock (_lock)
            {
                Dictionary<string, Dictionary<string, object>> next = CloneJobs(_jobs);
                bool changed = false;
                foreach (Dictionary<string, object> record in next.Values)
                {
                    // A process restart during a write is ambiguous: never replay it.
                    if (string.Equals((string)record["state"], "sending", StringComparison.Ordinal))
                    {
                        record["state"] = "unknown";
                        record["safe_to_retry"] = false;
                        if (!Json.Truthy(record["error"]))
                        {
                            record["error"] = "Bridge restarted during an active job";
                        }
                        record["updated_at"] = UtcNow();
                        changed = true;
                    }
                }
                if (changed)
                {
                    Persist(next);
                    _jobs = next;
                }
            }
        }

        private static Dictionary<string, Dictionary<string, object>> CloneJobs(
            Dictionary<string, Dictionary<string, object>> jobs)
        {
            Dictionary<string, Dictionary<string, object>> copy =
                new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, Dictionary<string, object>> pair in jobs)
            {
                copy[pair.Key] = Json.CloneObject(pair.Value);
            }
            return copy;
        }

        private void Persist(Dictionary<string, Dictionary<string, object>> jobs)
        {
            Dictionary<string, object> root = Json.NewObject();
            root["version"] = 1;
            Dictionary<string, object> map = Json.NewObject();
            foreach (KeyValuePair<string, Dictionary<string, object>> pair in jobs)
            {
                map[pair.Key] = pair.Value;
            }
            root["jobs"] = map;
            string text = Json.Stringify(root);
            byte[] bytes = new UTF8Encoding(false).GetBytes(text);
            string directory = Path.GetDirectoryName(_path);
            if (!string.IsNullOrEmpty(directory))
            {
                Directory.CreateDirectory(directory);
            }
            string temporary = _path + ".tmp";
            using (FileStream stream = new FileStream(temporary, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(_path))
            {
                try
                {
                    File.Replace(temporary, _path, _path + ".bak", true);
                }
                catch (Exception)
                {
                    File.Copy(temporary, _path, true);
                    File.Delete(temporary);
                }
            }
            else
            {
                File.Move(temporary, _path);
            }
        }

        public Dictionary<string, object> Get(string jobId)
        {
            lock (_lock)
            {
                Dictionary<string, object> record;
                if (!_jobs.TryGetValue(jobId, out record))
                {
                    return null;
                }
                return Json.CloneObject(record);
            }
        }

        public string FindUnresolvedFiscalJob(string excludeJobId)
        {
            lock (_lock)
            {
                foreach (KeyValuePair<string, Dictionary<string, object>> pair in _jobs)
                {
                    if (string.Equals(pair.Key, excludeJobId, StringComparison.Ordinal))
                    {
                        continue;
                    }
                    string operation = Json.StrOr(Json.Get(pair.Value, "operation"), "");
                    string state = Json.StrOr(Json.Get(pair.Value, "state"), "");
                    if ((operation == "invoice" || operation == "report_z") &&
                        (state == "queued" || state == "sending" || state == "unknown"))
                    {
                        return pair.Key;
                    }
                }
                return null;
            }
        }

        public Dictionary<string, object> CreateOrGet(
            string jobId, string payloadHash, string operation, out bool created)
        {
            lock (_lock)
            {
                Dictionary<string, Dictionary<string, object>> next = CloneJobs(_jobs);
                Dictionary<string, object> record;
                if (next.TryGetValue(jobId, out record))
                {
                    if (!string.Equals((string)record["payload_hash"], payloadHash, StringComparison.Ordinal))
                    {
                        if (string.Equals((string)record["state"], "failed", StringComparison.Ordinal) &&
                            Json.Truthy(record["safe_to_retry"]))
                        {
                            record["payload_hash"] = payloadHash;
                            record["operation"] = operation;
                            record["state"] = "queued";
                            record["result"] = null;
                            record["error"] = null;
                            record["safe_to_retry"] = false;
                            record["updated_at"] = UtcNow();
                            Persist(next);
                            _jobs = next;
                            created = true;
                            return Json.CloneObject(record);
                        }
                        throw new BridgeException(
                            "Idempotency key was reused with a different payload.",
                            false,
                            "failed");
                    }
                    created = false;
                    return Json.CloneObject(record);
                }
                string now = UtcNow();
                record = Json.NewObject();
                record["job_id"] = jobId;
                record["payload_hash"] = payloadHash;
                record["operation"] = operation;
                record["state"] = "queued";
                record["result"] = null;
                record["error"] = null;
                record["safe_to_retry"] = false;
                record["created_at"] = now;
                record["updated_at"] = now;
                next[jobId] = record;
                Persist(next);
                _jobs = next;
                created = true;
                return Json.CloneObject(record);
            }
        }

        public Dictionary<string, object> Update(
            string jobId, string state, Dictionary<string, object> result, string error, bool safeToRetry)
        {
            lock (_lock)
            {
                Dictionary<string, Dictionary<string, object>> next = CloneJobs(_jobs);
                Dictionary<string, object> record;
                if (!next.TryGetValue(jobId, out record))
                {
                    return null;
                }
                record["state"] = state;
                record["result"] = result == null ? null : (object)Json.CloneObject(result);
                record["error"] = error;
                record["safe_to_retry"] = safeToRetry;
                record["updated_at"] = UtcNow();
                Persist(next);
                _jobs = next;
                return Json.CloneObject(record);
            }
        }

        public Dictionary<string, object> ResultData(string jobId)
        {
            Dictionary<string, object> record = Get(jobId);
            if (record == null)
            {
                return Json.NewObject();
            }
            Dictionary<string, object> result = Json.AsObject(Json.Get(record, "result"));
            return result == null ? Json.NewObject() : Json.CloneObject(result);
        }

        public static Dictionary<string, object> Public(Dictionary<string, object> record)
        {
            if (record == null)
            {
                Dictionary<string, object> missing = Json.NewObject();
                missing["state"] = "not_found";
                // A missing durable record does not prove that the fiscal
                // device never received the job. Fail closed against replay.
                missing["safe_to_retry"] = false;
                return missing;
            }
            Dictionary<string, object> result = Json.AsObject(Json.Get(record, "result"));
            if (result == null)
            {
                result = Json.NewObject();
            }
            else
            {
                result = Json.CloneObject(result);
            }
            Dictionary<string, object> output = Json.NewObject();
            output["job_id"] = record["job_id"];
            output["operation"] = record["operation"];
            output["state"] = record["state"];
            output["result"] = result;
            output["error"] = record["error"];
            output["safe_to_retry"] = Json.Truthy(record["safe_to_retry"]);
            output["created_at"] = record["created_at"];
            output["updated_at"] = record["updated_at"];
            string[] mirrored = new string[]
            {
                "fiscal_number", "device_serial", "device_date", "z_counter", "simulation"
            };
            foreach (string field in mirrored)
            {
                if (result.ContainsKey(field))
                {
                    output[field] = Json.Clone(result[field]);
                }
            }
            return output;
        }
    }
}
