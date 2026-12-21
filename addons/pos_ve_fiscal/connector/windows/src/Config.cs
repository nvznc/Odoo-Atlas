using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace PosVeFiscalBridge
{
    public class ConfigException : Exception
    {
        public ConfigException(string message) : base(message) { }
    }

    public static class BridgeConfig
    {
        public const string DefaultTokenPlaceholder = "REPLACE_WITH_A_LONG_RANDOM_SECRET";

        public static Dictionary<string, object> Load(string path)
        {
            if (!File.Exists(path))
            {
                Fail("No existe el archivo de configuracion: " + path);
            }
            string text;
            try
            {
                text = File.ReadAllText(path, new UTF8Encoding(false));
            }
            catch (Exception error)
            {
                Fail("No se pudo leer la configuracion: " + error.Message);
                return null;
            }
            object parsed;
            try
            {
                parsed = Json.Parse(text);
            }
            catch (JsonParseException error)
            {
                Fail("config.json no es JSON valido: " + error.Message);
                return null;
            }
            Dictionary<string, object> config = Json.AsObject(parsed);
            if (config == null)
            {
                Fail("config.json debe ser un objeto JSON.");
                return null;
            }

            string host = Json.StrOr(Json.Get(config, "host"), "").Trim();
            if (host.ToLowerInvariant() == "localhost")
            {
                host = "127.0.0.1";
            }
            object clientsValue = Json.Get(config, "allowed_clients");
            if (host == "0.0.0.0")
            {
                if (!Json.Truthy(clientsValue))
                {
                    Fail("Binding to all interfaces requires allowed_clients with the Odoo server IP.");
                }
            }
            else
            {
                IPAddress address;
                if (!IPAddress.TryParse(host, out address))
                {
                    Fail("Bridge host must be 127.0.0.1 or a LAN/VPN IPv4 address.");
                }
                if (address.AddressFamily != AddressFamily.InterNetwork)
                {
                    Fail("Bridge host must be an IPv4 address.");
                }
                if (!(IsLoopbackV4(address) || IsPrivateV4(address) || IsLinkLocalV4(address)))
                {
                    Fail("Bridge host must be loopback, LAN or VPN.");
                }
                if (!IsLoopbackV4(address) && !Json.Truthy(clientsValue))
                {
                    Fail("A non-loopback bridge requires allowed_clients with the Odoo server IP.");
                }
            }

            if (clientsValue != null)
            {
                List<object> clients = Json.AsArray(clientsValue);
                if (clients == null)
                {
                    Fail("allowed_clients must be a list of IP addresses.");
                }
                foreach (object item in clients)
                {
                    string textItem = Json.PyStr(item).Trim();
                    IPAddress parsedClient;
                    if (!IPAddress.TryParse(textItem, out parsedClient))
                    {
                        Fail("allowed_clients contains an invalid IP address.");
                    }
                    if (parsedClient.AddressFamily != AddressFamily.InterNetwork ||
                        IsUnspecified(parsedClient))
                    {
                        Fail("allowed_clients only accepts specific IPv4 addresses.");
                    }
                }
            }

            object hostsValue = Json.Get(config, "allowed_hosts");
            if (hostsValue != null && Json.AsArray(hostsValue) == null)
            {
                Fail("allowed_hosts must be a list of host names or IP addresses.");
            }

            string token = Json.StrOr(Json.Get(config, "token"), "");
            if (token.Length == 0 || token == DefaultTokenPlaceholder)
            {
                Fail("Set a non-default bridge token in config.json.");
            }
            int port = Json.ToInt(Json.Get(config, "port"), 8765);
            if (port <= 0)
            {
                port = 8765;
            }
            if (port > 65535)
            {
                Fail("port must be between 1 and 65535.");
            }
            config["port"] = port;
            config["host"] = host;
            return config;
        }

        private static void Fail(string message)
        {
            throw new ConfigException(message);
        }

        public static bool IsLoopbackV4(IPAddress address)
        {
            byte[] b = address.GetAddressBytes();
            return b.Length == 4 && b[0] == 127;
        }

        public static bool IsLinkLocalV4(IPAddress address)
        {
            byte[] b = address.GetAddressBytes();
            return b.Length == 4 && b[0] == 169 && b[1] == 254;
        }

        public static bool IsPrivateV4(IPAddress address)
        {
            byte[] b = address.GetAddressBytes();
            if (b.Length != 4)
            {
                return false;
            }
            if (b[0] == 10)
            {
                return true;
            }
            if (b[0] == 172 && b[1] >= 16 && b[1] <= 31)
            {
                return true;
            }
            if (b[0] == 192 && b[1] == 168)
            {
                return true;
            }
            // Shared address space (CGNAT), treated as private by Python's ipaddress.
            if (b[0] == 100 && b[1] >= 64 && b[1] <= 127)
            {
                return true;
            }
            return false;
        }

        private static bool IsUnspecified(IPAddress address)
        {
            byte[] b = address.GetAddressBytes();
            foreach (byte value in b)
            {
                if (value != 0)
                {
                    return false;
                }
            }
            return true;
        }
    }
}
