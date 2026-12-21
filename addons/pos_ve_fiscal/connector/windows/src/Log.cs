using System;
using System.IO;
using System.Text;

namespace PosVeFiscalBridge
{
    public static class Log
    {
        private static readonly object Sync = new object();
        private static bool _fileMode;
        private static string _filePath;

        public static void InitConsole()
        {
            lock (Sync)
            {
                _fileMode = false;
                _filePath = null;
            }
        }

        public static void InitFile(string path)
        {
            lock (Sync)
            {
                _fileMode = true;
                _filePath = path;
            }
        }

        public static void Write(string line)
        {
            string text = "[" + JobStore.UtcNow() + "] " + line;
            lock (Sync)
            {
                if (!_fileMode)
                {
                    Console.WriteLine(text);
                    return;
                }
                if (string.IsNullOrEmpty(_filePath))
                {
                    return;
                }
                try
                {
                    string directory = Path.GetDirectoryName(_filePath);
                    if (!string.IsNullOrEmpty(directory))
                    {
                        Directory.CreateDirectory(directory);
                    }
                    FileInfo info = new FileInfo(_filePath);
                    if (info.Exists && info.Length > 5 * 1024 * 1024)
                    {
                        string rotated = _filePath + ".1";
                        if (File.Exists(rotated))
                        {
                            File.Delete(rotated);
                        }
                        File.Move(_filePath, rotated);
                    }
                    File.AppendAllText(_filePath, text + Environment.NewLine, new UTF8Encoding(false));
                }
                catch (Exception)
                {
                    // Logging must never take the bridge down.
                }
            }
        }
    }
}
