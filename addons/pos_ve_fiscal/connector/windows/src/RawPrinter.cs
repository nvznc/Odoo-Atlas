using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace PosVeFiscalBridge
{
    /// <summary>Win32 RAW spooling (winspool.drv) for the thermal printer queue.</summary>
    public static class RawPrinter
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        public struct DOC_INFO_1
        {
            [MarshalAs(UnmanagedType.LPWStr)]
            public string pDocName;
            [MarshalAs(UnmanagedType.LPWStr)]
            public string pOutputFile;
            [MarshalAs(UnmanagedType.LPWStr)]
            public string pDatatype;
        }

        [DllImport("winspool.drv", EntryPoint = "OpenPrinterW", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool OpenPrinter(string pPrinterName, out IntPtr phPrinter, IntPtr pDefault);

        [DllImport("winspool.drv", EntryPoint = "ClosePrinter", SetLastError = true)]
        private static extern bool ClosePrinter(IntPtr hPrinter);

        [DllImport("winspool.drv", EntryPoint = "StartDocPrinterW", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern int StartDocPrinter(IntPtr hPrinter, int level, ref DOC_INFO_1 pDocInfo);

        [DllImport("winspool.drv", EntryPoint = "EndDocPrinter", SetLastError = true)]
        private static extern bool EndDocPrinter(IntPtr hPrinter);

        [DllImport("winspool.drv", EntryPoint = "StartPagePrinter", SetLastError = true)]
        private static extern bool StartPagePrinter(IntPtr hPrinter);

        [DllImport("winspool.drv", EntryPoint = "EndPagePrinter", SetLastError = true)]
        private static extern bool EndPagePrinter(IntPtr hPrinter);

        [DllImport("winspool.drv", EntryPoint = "WritePrinter", SetLastError = true)]
        private static extern bool WritePrinter(IntPtr hPrinter, byte[] pBytes, int count, out int written);

        [DllImport("winspool.drv", EntryPoint = "AbortPrinter", SetLastError = true)]
        private static extern bool AbortPrinter(IntPtr hPrinter);

        public static void SendRaw(string printerName, byte[] data)
        {
            printerName = (printerName ?? "").Trim();
            if (printerName.Length == 0)
            {
                throw new InvalidOperationException("Windows printer queue name is empty.");
            }
            if (data == null || data.Length == 0)
            {
                throw new InvalidOperationException("Thermal receipt data is empty.");
            }
            IntPtr printer = IntPtr.Zero;
            bool documentStarted = false;
            try
            {
                if (!OpenPrinter(printerName, out printer, IntPtr.Zero))
                {
                    int error = Marshal.GetLastWin32Error();
                    throw new RawPrinterOpenException(
                        "No se pudo abrir la cola Windows '" + printerName + "': " + Win32Message(error));
                }
                DOC_INFO_1 info = new DOC_INFO_1();
                info.pDocName = "Odoo POS - recibo no fiscal";
                info.pOutputFile = null;
                info.pDatatype = "RAW";
                if (StartDocPrinter(printer, 1, ref info) == 0)
                {
                    int error = Marshal.GetLastWin32Error();
                    throw new RawPrinterOpenException(
                        "No se pudo iniciar el documento en la cola Windows: " + Win32Message(error));
                }
                documentStarted = true;
                if (!StartPagePrinter(printer))
                {
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                }
                int offset = 0;
                while (offset < data.Length)
                {
                    int chunk = data.Length - offset;
                    byte[] buffer;
                    if (offset == 0)
                    {
                        buffer = data;
                    }
                    else
                    {
                        buffer = new byte[chunk];
                        Array.Copy(data, offset, buffer, 0, chunk);
                    }
                    int written;
                    if (!WritePrinter(printer, buffer, chunk, out written))
                    {
                        throw new Win32Exception(Marshal.GetLastWin32Error());
                    }
                    if (written <= 0)
                    {
                        throw new InvalidOperationException("WritePrinter no escribio bytes.");
                    }
                    offset += written;
                }
                if (!EndPagePrinter(printer))
                {
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                }
                if (!EndDocPrinter(printer))
                {
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                }
                documentStarted = false;
            }
            finally
            {
                if (printer != IntPtr.Zero)
                {
                    if (documentStarted)
                    {
                        try
                        {
                            AbortPrinter(printer);
                        }
                        catch (Exception)
                        {
                        }
                    }
                    try
                    {
                        ClosePrinter(printer);
                    }
                    catch (Exception)
                    {
                    }
                }
            }
        }

        private static string Win32Message(int error)
        {
            if (error == 0)
            {
                return "error desconocido";
            }
            return new System.ComponentModel.Win32Exception(error).Message;
        }
    }

    public class RawPrinterOpenException : Exception
    {
        public RawPrinterOpenException(string message) : base(message) { }
    }
}
