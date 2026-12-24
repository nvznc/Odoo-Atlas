using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace PosVeFiscalBridge
{
    /// <summary>
    /// Minimal HTTP/1.1 server over TcpListener (one request per connection).
    /// Avoids http.sys URL ACL requirements while keeping the same endpoints
    /// and authorization model as the reference bridge.
    /// </summary>
    public sealed class HttpServer
    {
        private const int MaxBodySize = 2097152;
        private const int MaxHeaderSize = 65536;

        private readonly Dictionary<string, object> _config;
        private readonly FiscalBridge _bridge;
        private TcpListener _listener;
        private Thread _thread;
        private volatile bool _stopping;
        private int _port;

        public HttpServer(Dictionary<string, object> config, FiscalBridge bridge)
        {
            _config = config;
            _bridge = bridge;
        }

        public int Port
        {
            get { return _port; }
        }

        public void Start()
        {
            string host = Json.StrOr(Json.Get(_config, "host"), "127.0.0.1");
            int port = Json.ToInt(Json.Get(_config, "port"), 8765);
            if (port <= 0)
            {
                port = 8765;
            }
            IPAddress address;
            if (!IPAddress.TryParse(host, out address))
            {
                throw new InvalidOperationException("Host invalido: " + host);
            }
            _listener = new TcpListener(address, port);
            _listener.Start();
            _port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            _thread = new Thread(AcceptLoop);
            _thread.IsBackground = true;
            _thread.Start();
        }

        public void Stop()
        {
            _stopping = true;
            try
            {
                if (_listener != null)
                {
                    _listener.Stop();
                }
            }
            catch (Exception)
            {
            }
            try
            {
                if (_thread != null && _thread.IsAlive)
                {
                    _thread.Join(2000);
                }
            }
            catch (Exception)
            {
            }
        }

        private void AcceptLoop()
        {
            while (!_stopping)
            {
                TcpClient client;
                try
                {
                    client = _listener.AcceptTcpClient();
                }
                catch (SocketException)
                {
                    if (_stopping)
                    {
                        break;
                    }
                    continue;
                }
                catch (ObjectDisposedException)
                {
                    break;
                }
                catch (InvalidOperationException)
                {
                    break;
                }
                Thread worker = new Thread(delegate() { HandleClient(client); });
                worker.IsBackground = true;
                worker.Start();
            }
        }

        private static string NormalizeClient(string address)
        {
            string value = (address ?? "").Trim().ToLowerInvariant();
            if (value.StartsWith("::ffff:", StringComparison.Ordinal))
            {
                value = value.Substring("::ffff:".Length);
            }
            return value;
        }

        private void HandleClient(TcpClient client)
        {
            string remote = "unknown";
            string method = "-";
            string target = "-";
            int status = 500;
            try
            {
                remote = NormalizeClient(((IPEndPoint)client.Client.RemoteEndPoint).Address.ToString());
                client.ReceiveTimeout = 30000;
                client.SendTimeout = 30000;
                NetworkStream stream = client.GetStream();
                ConnectionReader reader = new ConnectionReader(stream);
                RequestHead head;
                try
                {
                    head = ReadHead(reader);
                }
                catch (InvalidDataException)
                {
                    status = 431;
                    SendJson(stream, status, ErrorObject("header_too_large"));
                    return;
                }
                if (head == null)
                {
                    return;
                }
                method = head.Method;
                target = head.Target;
                if (!IsAuthorized(head, remote))
                {
                    status = SendJson(stream, 403, ErrorObject("forbidden"));
                    return;
                }
                string path = PathOnly(head.Target);
                if (head.Method == "GET")
                {
                    if (path == "/v1/health")
                    {
                        Dictionary<string, object> health = Json.NewObject();
                        health["ok"] = true;
                        health["version"] = "1.0";
                        health["simulation_mode"] = CfgBool("simulation_mode", true);
                        health["allow_fiscal_operations"] = CfgBool("allow_fiscal_operations", false);
                        health["allow_thermal_printing"] = CfgBool("allow_thermal_printing", false);
                        status = SendJson(stream, 200, health);
                        return;
                    }
                    if (path.StartsWith("/v1/jobs/", StringComparison.Ordinal))
                    {
                        string jobId = Unquote(path.Substring("/v1/jobs/".Length));
                        status = SendJson(stream, 200, _bridge.Status(jobId));
                        return;
                    }
                    status = SendJson(stream, 404, ErrorObject("not_found"));
                    return;
                }
                if (head.Method == "POST")
                {
                    bool isSubmit = path == "/v1/jobs";
                    bool isDeviceStatus = path == "/v1/status";
                    bool isReconcile = path.StartsWith("/v1/jobs/", StringComparison.Ordinal) &&
                                       path.EndsWith("/reconcile", StringComparison.Ordinal);
                    bool isManualReconcile = path.StartsWith("/v1/jobs/", StringComparison.Ordinal) &&
                                             path.EndsWith("/manual-reconcile", StringComparison.Ordinal);
                    if (!isSubmit && !isReconcile && !isManualReconcile && !isDeviceStatus)
                    {
                        status = SendJson(stream, 404, ErrorObject("not_found"));
                        return;
                    }
                    string lengthText = GetHeader(head, "Content-Length");
                    if (string.IsNullOrEmpty(lengthText))
                    {
                        lengthText = "0";
                    }
                    int length;
                    if (!int.TryParse(
                            lengthText.Trim(),
                            NumberStyles.Integer,
                            CultureInfo.InvariantCulture,
                            out length))
                    {
                        status = SendJson(stream, 400, ErrorObject("invalid_content_length"));
                        return;
                    }
                    if (length < 1 || length > MaxBodySize)
                    {
                        status = SendJson(stream, 413, ErrorObject("request_too_large"));
                        return;
                    }
                    byte[] bodyBytes;
                    try
                    {
                        bodyBytes = reader.ReadExact(length);
                    }
                    catch (EndOfStreamException)
                    {
                        status = SendJson(stream, 400, ErrorObject("incomplete_body"));
                        return;
                    }
                    string bodyText;
                    try
                    {
                        bodyText = new UTF8Encoding(false, true).GetString(bodyBytes);
                    }
                    catch (DecoderFallbackException error)
                    {
                        status = SendJson(stream, 400, ErrorObject(error.Message));
                        return;
                    }
                    Dictionary<string, object> body;
                    try
                    {
                        object parsed = Json.Parse(bodyText);
                        body = Json.AsObject(parsed);
                        if (body == null)
                        {
                            throw new JsonParseException("JSON body must be an object.");
                        }
                    }
                    catch (JsonParseException error)
                    {
                        status = SendJson(stream, 400, ErrorObject(error.Message));
                        return;
                    }
                    try
                    {
                        Dictionary<string, object> result;
                        if (isSubmit)
                        {
                            result = _bridge.Submit(body);
                        }
                        else if (isDeviceStatus)
                        {
                            result = _bridge.CheckFiscalStatus(body);
                        }
                        else if (isManualReconcile)
                        {
                            int prefix = "/v1/jobs/".Length;
                            int suffix = "/manual-reconcile".Length;
                            string jobId = Unquote(path.Substring(prefix, path.Length - prefix - suffix));
                            result = _bridge.ManualReconcile(jobId, body);
                        }
                        else
                        {
                            int prefix = "/v1/jobs/".Length;
                            int suffix = "/reconcile".Length;
                            string jobId = Unquote(path.Substring(prefix, path.Length - prefix - suffix));
                            result = _bridge.Reconcile(jobId, body);
                        }
                        status = SendJson(stream, 200, result);
                    }
                    catch (BridgeException error)
                    {
                        Dictionary<string, object> detail = Json.NewObject();
                        detail["error"] = error.Message;
                        detail["safe_to_retry"] = error.SafeToRetry;
                        status = SendJson(stream, 400, detail);
                    }
                    catch (Exception error)
                    {
                        Log.Write(remote + " internal error: " + error.Message);
                        status = SendJson(stream, 500, ErrorObject("internal_error"));
                    }
                    return;
                }
                status = SendJson(stream, 405, ErrorObject("method_not_allowed"));
            }
            catch (Exception error)
            {
                Log.Write(remote + " connection error: " + error.Message);
                try
                {
                    status = SendJson(client.GetStream(), 500, ErrorObject("internal_error"));
                }
                catch (Exception)
                {
                }
            }
            finally
            {
                try
                {
                    client.Close();
                }
                catch (Exception)
                {
                }
                Log.Write(remote + " \"" + method + " " + target + "\" " + status);
            }
        }

        private bool CfgBool(string key, bool fallback)
        {
            if (_config.ContainsKey(key))
            {
                return Json.Truthy(_config[key]);
            }
            return fallback;
        }

        private bool IsAuthorized(RequestHead head, string remote)
        {
            HashSet<string> allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            List<object> allowedRaw = Json.AsArray(Json.Get(_config, "allowed_clients"));
            if (allowedRaw != null)
            {
                foreach (object item in allowedRaw)
                {
                    string text = Json.PyStr(item).Trim().ToLowerInvariant();
                    if (text.Length > 0)
                    {
                        allowed.Add(text);
                    }
                }
            }
            bool clientOk = allowed.Count == 0
                ? (remote == "127.0.0.1" || remote == "::1")
                : allowed.Contains(remote);
            if (!clientOk)
            {
                return false;
            }
            string hostHeader = GetHeader(head, "Host") ?? "";
            string host = ExtractHost(hostHeader).ToLowerInvariant();
            if (host.Length == 0)
            {
                return false;
            }
            if (host != "127.0.0.1" && host != "localhost")
            {
                IPAddress parsed;
                if (!IPAddress.TryParse(host, out parsed))
                {
                    bool hostAllowed = false;
                    List<object> hosts = Json.AsArray(Json.Get(_config, "allowed_hosts"));
                    if (hosts != null)
                    {
                        foreach (object item in hosts)
                        {
                            if (string.Equals(
                                    Json.PyStr(item).Trim().ToLowerInvariant(),
                                    host,
                                    StringComparison.Ordinal))
                            {
                                hostAllowed = true;
                                break;
                            }
                        }
                    }
                    if (!hostAllowed)
                    {
                        return false;
                    }
                }
            }
            string origin = GetHeader(head, "Origin");
            if (!string.IsNullOrEmpty(origin))
            {
                // Calls are server-to-server from Odoo; browser origins are not accepted.
                return false;
            }
            string authorization = GetHeader(head, "Authorization") ?? "";
            string supplied;
            if (authorization.StartsWith("Bearer ", StringComparison.Ordinal))
            {
                supplied = authorization.Substring("Bearer ".Length).Trim();
            }
            else
            {
                supplied = authorization.Trim();
            }
            string expected = Json.StrOr(Json.Get(_config, "token"), "");
            return expected.Length > 0 && FixedTimeEquals(supplied, expected);
        }

        private static bool FixedTimeEquals(string supplied, string expected)
        {
            byte[] a = Encoding.UTF8.GetBytes(supplied);
            byte[] b = Encoding.UTF8.GetBytes(expected);
            if (a.Length != b.Length)
            {
                return false;
            }
            int difference = 0;
            for (int i = 0; i < a.Length; i++)
            {
                difference |= a[i] ^ b[i];
            }
            return difference == 0;
        }

        private static string ExtractHost(string rawHeader)
        {
            string raw = (rawHeader ?? "").Trim();
            if (raw.Length == 0)
            {
                return "";
            }
            if (raw[0] == '[')
            {
                int end = raw.IndexOf(']');
                if (end < 0)
                {
                    return "";
                }
                return raw.Substring(1, end - 1);
            }
            int first = raw.IndexOf(':');
            int last = raw.LastIndexOf(':');
            if (first > 0 && first == last)
            {
                return raw.Substring(0, first);
            }
            return raw;
        }

        private static string PathOnly(string target)
        {
            if (target == null)
            {
                return "";
            }
            int query = target.IndexOf('?');
            return query >= 0 ? target.Substring(0, query) : target;
        }

        private static string Unquote(string value)
        {
            if (string.IsNullOrEmpty(value))
            {
                return "";
            }
            try
            {
                return Uri.UnescapeDataString(value.Replace("+", "%2B"));
            }
            catch (Exception)
            {
                return value;
            }
        }

        private static string GetHeader(RequestHead head, string name)
        {
            string value;
            if (head.Headers.TryGetValue(name, out value))
            {
                return value;
            }
            return null;
        }

        private static Dictionary<string, object> ErrorObject(string message)
        {
            Dictionary<string, object> error = Json.NewObject();
            error["error"] = message;
            return error;
        }

        private static string ReasonPhrase(int status)
        {
            switch (status)
            {
                case 200: return "OK";
                case 400: return "Bad Request";
                case 403: return "Forbidden";
                case 404: return "Not Found";
                case 405: return "Method Not Allowed";
                case 413: return "Payload Too Large";
                case 431: return "Request Header Fields Too Large";
                default: return "Internal Server Error";
            }
        }

        private static int SendJson(NetworkStream stream, int status, Dictionary<string, object> payload)
        {
            string json = Json.Stringify(payload);
            byte[] body = new UTF8Encoding(false).GetBytes(json);
            string headers = "HTTP/1.1 " + status.ToString(CultureInfo.InvariantCulture) + " " +
                             ReasonPhrase(status) + "\r\n" +
                             "Content-Type: application/json; charset=utf-8\r\n" +
                             "Content-Length: " + body.Length.ToString(CultureInfo.InvariantCulture) + "\r\n" +
                             "Cache-Control: no-store\r\n" +
                             "Connection: close\r\n\r\n";
            byte[] headerBytes = Encoding.ASCII.GetBytes(headers);
            stream.Write(headerBytes, 0, headerBytes.Length);
            stream.Write(body, 0, body.Length);
            stream.Flush();
            return status;
        }

        private static RequestHead ReadHead(ConnectionReader reader)
        {
            List<byte> collected = new List<byte>();
            int matched = 0;
            while (true)
            {
                int value = reader.ReadByte();
                if (value < 0)
                {
                    if (collected.Count == 0)
                    {
                        return null;
                    }
                    throw new InvalidDataException("Incomplete HTTP header.");
                }
                collected.Add((byte)value);
                byte b = (byte)value;
                if (b == 13 && matched == 0)
                {
                    matched = 1;
                }
                else if (b == 10 && matched == 1)
                {
                    matched = 2;
                }
                else if (b == 13 && matched == 2)
                {
                    matched = 3;
                }
                else if (b == 10 && matched == 3)
                {
                    break;
                }
                else
                {
                    matched = 0;
                }
                if (collected.Count > MaxHeaderSize)
                {
                    throw new InvalidDataException("HTTP header too large.");
                }
            }
            string headerText = Encoding.GetEncoding("ISO-8859-1").GetString(collected.ToArray());
            string[] lines = headerText.Split(new string[] { "\r\n" }, StringSplitOptions.None);
            if (lines.Length == 0 || lines[0].Length == 0)
            {
                throw new InvalidDataException("Empty HTTP request line.");
            }
            string[] requestParts = lines[0].Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if (requestParts.Length < 2)
            {
                throw new InvalidDataException("Malformed HTTP request line.");
            }
            RequestHead head = new RequestHead();
            head.Method = requestParts[0];
            head.Target = requestParts[1];
            head.Headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 1; i < lines.Length; i++)
            {
                string line = lines[i];
                if (line.Length == 0)
                {
                    break;
                }
                int colon = line.IndexOf(':');
                if (colon <= 0)
                {
                    continue;
                }
                string name = line.Substring(0, colon).Trim();
                string value = line.Substring(colon + 1).Trim();
                if (!head.Headers.ContainsKey(name))
                {
                    head.Headers[name] = value;
                }
            }
            return head;
        }

        private sealed class RequestHead
        {
            public string Method;
            public string Target;
            public Dictionary<string, string> Headers;
        }

        private sealed class ConnectionReader
        {
            private readonly NetworkStream _stream;
            private readonly byte[] _buffer = new byte[8192];
            private int _position;
            private int _length;

            public ConnectionReader(NetworkStream stream)
            {
                _stream = stream;
            }

            public int ReadByte()
            {
                if (_position >= _length)
                {
                    _length = _stream.Read(_buffer, 0, _buffer.Length);
                    _position = 0;
                    if (_length <= 0)
                    {
                        return -1;
                    }
                }
                return _buffer[_position++];
            }

            public byte[] ReadExact(int count)
            {
                byte[] result = new byte[count];
                int filled = 0;
                while (filled < count)
                {
                    if (_position < _length)
                    {
                        int take = Math.Min(_length - _position, count - filled);
                        Buffer.BlockCopy(_buffer, _position, result, filled, take);
                        _position += take;
                        filled += take;
                    }
                    else
                    {
                        _length = _stream.Read(_buffer, 0, _buffer.Length);
                        _position = 0;
                        if (_length <= 0)
                        {
                            throw new EndOfStreamException("Incomplete HTTP body.");
                        }
                    }
                }
                return result;
            }
        }
    }
}
