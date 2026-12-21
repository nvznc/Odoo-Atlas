using System;
using System.Collections.Generic;
using System.Text;

namespace PosVeFiscalBridge
{
    /// <summary>Minimal TFHKA direct-protocol codec (manual V8.5.0).</summary>
    public class ProtocolException : Exception
    {
        public ProtocolException(string message) : base(message) { }
    }

    /// <summary>The printer explicitly rejected a command (NAK or bad status).</summary>
    public class DeviceRejectedException : ProtocolException
    {
        public DeviceRejectedException(string message) : base(message) { }
    }

    /// <summary>No response arrived within the configured timeout.</summary>
    public class DeviceTimeoutException : ProtocolException
    {
        public DeviceTimeoutException(string message) : base(message) { }
    }

    public static class TfhkaProtocol
    {
        public const byte STX = 0x02;
        public const byte ENQ = 0x05;
        public const byte ETX = 0x03;
        public const byte ACK = 0x06;
        public const byte NAK = 0x15;
        public const byte ETB = 0x17;
        public const byte EOT = 0x04;

        private static readonly Encoding Cp850 = Encoding.GetEncoding(
            850, EncoderFallback.ReplacementFallback, DecoderFallback.ReplacementFallback);

        public static Encoding Cp850Encoding
        {
            get { return Cp850; }
        }

        public static byte[] EncodeData(string data)
        {
            return EncodeData(data, Cp850);
        }

        public static byte[] EncodeData(string data, Encoding encoding)
        {
            if (data == null || data.Length == 0)
            {
                throw new ProtocolException("DATA must be a non-empty string.");
            }
            byte[] raw = encoding.GetBytes(data);
            foreach (byte value in raw)
            {
                if (value == STX || value == ETX)
                {
                    throw new ProtocolException("DATA contains a reserved framing byte.");
                }
            }
            return raw;
        }

        public static byte Lrc(byte[] data)
        {
            int value = ETX;
            foreach (byte item in data)
            {
                value ^= item;
            }
            return (byte)(value & 0xFF);
        }

        public static byte[] Frame(string data)
        {
            return Frame(data, Cp850);
        }

        public static byte[] Frame(string data, Encoding encoding)
        {
            byte[] raw = EncodeData(data, encoding);
            byte[] output = new byte[raw.Length + 3];
            output[0] = STX;
            Array.Copy(raw, 0, output, 1, raw.Length);
            output[raw.Length + 1] = ETX;
            output[raw.Length + 2] = Lrc(raw);
            return output;
        }

        public static byte[] ValidateFrame(byte[] frameBytes)
        {
            if (frameBytes == null || frameBytes.Length < 4 || frameBytes[0] != STX)
            {
                throw new ProtocolException("Invalid response frame.");
            }
            int etxIndex = -1;
            for (int i = 1; i < frameBytes.Length; i++)
            {
                if (frameBytes[i] == ETX)
                {
                    etxIndex = i;
                    break;
                }
            }
            if (etxIndex < 0)
            {
                throw new ProtocolException("Response frame has no ETX.");
            }
            if (etxIndex != frameBytes.Length - 2)
            {
                throw new ProtocolException("Unexpected bytes after ETX.");
            }
            int dataLength = etxIndex - 1;
            byte[] data = new byte[dataLength];
            Array.Copy(frameBytes, 1, data, 0, dataLength);
            if (frameBytes[frameBytes.Length - 1] != Lrc(data))
            {
                throw new ProtocolException("Response LRC mismatch.");
            }
            return data;
        }

        public static string DecodeAsciiIgnore(byte[] data, int index, int count)
        {
            StringBuilder builder = new StringBuilder();
            int end = Math.Min(data.Length, index + count);
            for (int i = index; i < end; i++)
            {
                byte value = data[i];
                if (value < 128)
                {
                    builder.Append((char)value);
                }
            }
            return builder.ToString();
        }
    }
}
