using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace TradeSphere
{
    internal static class Launcher
    {
        private const string DefaultUrl = "http://localhost:8000/app";

        [STAThread]
        private static void Main(string[] args)
        {
            try
            {
                string dir = AppDomain.CurrentDomain.BaseDirectory;
                string url = ReadUrl(Path.Combine(dir, "config.ini"));
                string browser = FindBrowser();
                if (browser != null)
                {
                    ProcessStartInfo info = new ProcessStartInfo();
                    info.FileName = browser;
                    info.Arguments = "--app=\"" + url + "\" --window-size=1440,900";
                    info.UseShellExecute = false;
                    Process.Start(info);
                }
                else
                {
                    ProcessStartInfo info = new ProcessStartInfo();
                    info.FileName = url;
                    info.UseShellExecute = true;
                    Process.Start(info);
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Не удалось открыть TradeSphere.\n\n" + ex.Message,
                    "TradeSphere",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }

        private static string ReadUrl(string configPath)
        {
            try
            {
                if (File.Exists(configPath))
                {
                    string[] lines = File.ReadAllLines(configPath);
                    for (int i = 0; i < lines.Length; i++)
                    {
                        string line = lines[i].Trim();
                        if (line.StartsWith("Url=", StringComparison.OrdinalIgnoreCase))
                        {
                            string value = line.Substring(4).Trim();
                            if (value.StartsWith("http://", StringComparison.OrdinalIgnoreCase)
                                || value.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                            {
                                return value;
                            }
                        }
                    }
                }
            }
            catch
            {
                // fall through to default
            }
            return DefaultUrl;
        }

        private static string FindBrowser()
        {
            string[] candidates = new string[]
            {
                Environment.ExpandEnvironmentVariables(@"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
                Environment.ExpandEnvironmentVariables(@"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
                Environment.ExpandEnvironmentVariables(@"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
                Environment.ExpandEnvironmentVariables(@"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                Environment.ExpandEnvironmentVariables(@"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                Environment.ExpandEnvironmentVariables(@"%LocalAppData%\Microsoft\Edge\Application\msedge.exe")
            };
            for (int i = 0; i < candidates.Length; i++)
            {
                if (File.Exists(candidates[i]))
                {
                    return candidates[i];
                }
            }
            return null;
        }
    }
}
