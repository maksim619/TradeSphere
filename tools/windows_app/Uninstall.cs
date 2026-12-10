using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using Microsoft.Win32;

namespace TradeSphereUninstall
{
    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            bool silent = Array.Exists(
                args,
                delegate(string value)
                {
                    return string.Equals(value, "/silent", StringComparison.OrdinalIgnoreCase);
                }
            );
            if (!silent)
            {
                DialogResult answer = MessageBox.Show(
                    "Удалить TradeSphere с этого компьютера?",
                    "Удаление TradeSphere",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question
                );
                if (answer != DialogResult.Yes)
                {
                    return;
                }
            }

            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            try
            {
                DeleteShortcut(
                    Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                        "TradeSphere.lnk"
                    )
                );
                string startMenu = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                    "Programs",
                    "TradeSphere"
                );
                if (Directory.Exists(startMenu))
                {
                    Directory.Delete(startMenu, true);
                }
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(
                    @"Software\Microsoft\Windows\CurrentVersion\Uninstall", true
                ))
                {
                    if (key != null)
                    {
                        key.DeleteSubKeyTree("TradeSphere", false);
                    }
                }
            }
            catch
            {
                // Продолжаем удаление файлов даже при ошибке ярлыков.
            }

            try
            {
                ProcessStartInfo info = new ProcessStartInfo();
                info.FileName = "cmd.exe";
                info.Arguments = "/c timeout /t 2 >nul & rmdir /s /q \"" + dir + "\"";
                info.WorkingDirectory = Path.GetTempPath();
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                info.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(info);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Не удалось завершить удаление.\n\n" + ex.Message,
                    "TradeSphere",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }

        private static void DeleteShortcut(string path)
        {
            if (File.Exists(path))
            {
                File.Delete(path);
            }
        }
    }
}
