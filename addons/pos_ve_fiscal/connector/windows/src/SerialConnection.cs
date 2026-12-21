using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO.Ports;

namespace PosVeFiscalBridge
{
    /// <summary>
    /// Wrapper around System.IO.Ports.SerialPort configured for the TFHKA
    /// serial profile (9600 8E1, optional RTS/CTS) using native Windows APIs.
    /// </summary>
    public sealed class SerialConnection
    {
        private readonly SerialPort _port;

        public SerialConnection(Dictionary<string, object> device)
        {
            string portName = Json.StrOr(Json.Get(device, "serial_port"), "");
            if (portName.Length == 0)
            {
                throw new ArgumentException("El perfil no indica puerto COM.");
            }
            double timeoutSeconds = 8.0;
            object timeoutValue = Json.Get(device, "timeout_seconds");
            if (Json.Truthy(timeoutValue))
            {
                double parsed;
                if (double.TryParse(
                        Json.PyStr(timeoutValue),
                        NumberStyles.Float,
                        CultureInfo.InvariantCulture,
                        out parsed) && parsed > 0)
                {
                    timeoutSeconds = parsed;
                }
            }
            int timeoutMs = (int)Math.Min(int.MaxValue, Math.Max(1.0, timeoutSeconds * 1000.0));
            bool rtsCts = true;
            if (device.ContainsKey("rts_cts"))
            {
                rtsCts = Json.Truthy(device["rts_cts"]);
            }
            _port = new SerialPort(portName, 9600, Parity.Even, 8, StopBits.One);
            _port.Handshake = rtsCts ? Handshake.RequestToSend : Handshake.None;
            _port.ReadTimeout = timeoutMs;
            _port.WriteTimeout = timeoutMs;
            _port.ReadBufferSize = 4096;
            _port.Open();
        }

        public void Write(byte[] data)
        {
            _port.Write(data, 0, data.Length);
            try
            {
                _port.BaseStream.Flush();
            }
            catch (Exception)
            {
                // SerialPort.Write is synchronous; Flush is best-effort.
            }
        }

        public byte ReadByte(string timeoutMessage)
        {
            byte[] buffer = new byte[1];
            try
            {
                int read = _port.Read(buffer, 0, 1);
                if (read < 1)
                {
                    throw new DeviceTimeoutException(timeoutMessage);
                }
                return buffer[0];
            }
            catch (TimeoutException)
            {
                throw new DeviceTimeoutException(timeoutMessage);
            }
        }

        public void Close()
        {
            try
            {
                _port.Close();
            }
            catch (Exception)
            {
            }
            try
            {
                _port.Dispose();
            }
            catch (Exception)
            {
            }
        }
    }
}
