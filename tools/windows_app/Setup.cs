using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

namespace TradeSphereSetup
{
    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            bool silent = Array.Exists(
                args,
                delegate(string value)
                {
                    return string.Equals(value, "/silent", StringComparison.OrdinalIgnoreCase);
                }
            );
            if (silent)
            {
                Installer.Install(null);
                return;
            }
            try
            {
                Application.Run(new SetupForm());
            }
            catch (Exception ex)
            {
                ReportError(ex);
            }
        }

        private static void ReportError(Exception ex)
        {
            try
            {
                string path = System.IO.Path.Combine(
                    System.IO.Path.GetTempPath(),
                    "TradeSphereSetup-error.log"
                );
                System.IO.File.WriteAllText(
                    path, DateTime.Now.ToString("u") + "\n" + ex.ToString()
                );
            }
            catch
            {
                // ignore
            }
            MessageBox.Show(
                "Не удалось открыть установщик.\n\n" + ex.Message,
                "TradeSphere",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
        }
    }

    public static class Installer
    {
        public static string SourceDir
        {
            get { return AppDomain.CurrentDomain.BaseDirectory; }
        }

        public static string InstallDir
        {
            get
            {
                return Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "TradeSphere"
                );
            }
        }

        public static void Install(Action<string> progress)
        {
            string source = SourceDir;
            string target = InstallDir;
            Directory.CreateDirectory(target);

            string[] files = new string[]
            {
                "TradeSphere.exe",
                "Uninstall.exe",
                "TradeSphere.ico",
                "config.ini",
                "README.txt"
            };
            for (int i = 0; i < files.Length; i++)
            {
                string from = Path.Combine(source, files[i]);
                if (!File.Exists(from) && files[i] == "config.ini")
                {
                    File.WriteAllText(
                        Path.Combine(target, files[i]),
                        "[app]\nUrl=http://localhost:8000/app\n"
                    );
                    continue;
                }
                if (!File.Exists(from))
                {
                    throw new FileNotFoundException(
                        "В архиве отсутствует файл установки: " + files[i],
                        from
                    );
                }
                if (progress != null) progress("Копирование " + files[i] + "…");
                File.Copy(from, Path.Combine(target, files[i]), true);
            }

            if (progress != null) progress("Создание ярлыков…");
            string launcher = Path.Combine(target, "TradeSphere.exe");
            string icon = Path.Combine(target, "TradeSphere.ico");
            string uninstall = Path.Combine(target, "Uninstall.exe");

            string desktop = Environment.GetFolderPath(
                Environment.SpecialFolder.DesktopDirectory
            );
            CreateShortcut(
                Path.Combine(desktop, "TradeSphere.lnk"),
                launcher,
                "",
                target,
                icon,
                "TradeSphere — AI-терминал трейдера"
            );

            string startMenu = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                "Programs",
                "TradeSphere"
            );
            Directory.CreateDirectory(startMenu);
            CreateShortcut(
                Path.Combine(startMenu, "TradeSphere.lnk"),
                launcher,
                "",
                target,
                icon,
                "TradeSphere — AI-терминал трейдера"
            );
            CreateShortcut(
                Path.Combine(startMenu, "Удалить TradeSphere.lnk"),
                uninstall,
                "",
                target,
                icon,
                "Удалить TradeSphere"
            );

            if (progress != null) progress("Регистрация в Windows…");
            WriteUninstallEntry(target, icon, uninstall);
            if (progress != null) progress("Готово");
        }

        public static void Launch()
        {
            string launcher = Path.Combine(InstallDir, "TradeSphere.exe");
            if (File.Exists(launcher))
            {
                Process.Start(launcher);
            }
        }

        private static void WriteUninstallEntry(
            string target, string icon, string uninstall
        )
        {
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Uninstall\TradeSphere"
            ))
            {
                if (key == null) return;
                key.SetValue("DisplayName", "TradeSphere");
                key.SetValue("DisplayVersion", "1.0.0");
                key.SetValue("Publisher", "TradeSphere");
                key.SetValue("InstallLocation", target);
                key.SetValue("DisplayIcon", icon);
                key.SetValue("UninstallString", "\"" + uninstall + "\"");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        private static void CreateShortcut(
            string path,
            string target,
            string arguments,
            string workingDirectory,
            string icon,
            string description
        )
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null)
            {
                throw new InvalidOperationException("WScript.Shell недоступен");
            }
            object shell = Activator.CreateInstance(shellType);
            object shortcut = shellType.InvokeMember(
                "CreateShortcut",
                BindingFlags.InvokeMethod,
                null,
                shell,
                new object[] { path }
            );
            Type shortcutType = shortcut.GetType();
            shortcutType.InvokeMember(
                "TargetPath", BindingFlags.SetProperty, null, shortcut,
                new object[] { target }
            );
            shortcutType.InvokeMember(
                "Arguments", BindingFlags.SetProperty, null, shortcut,
                new object[] { arguments }
            );
            shortcutType.InvokeMember(
                "WorkingDirectory", BindingFlags.SetProperty, null, shortcut,
                new object[] { workingDirectory }
            );
            shortcutType.InvokeMember(
                "IconLocation", BindingFlags.SetProperty, null, shortcut,
                new object[] { icon }
            );
            shortcutType.InvokeMember(
                "Description", BindingFlags.SetProperty, null, shortcut,
                new object[] { description }
            );
            shortcutType.InvokeMember(
                "Save", BindingFlags.InvokeMethod, null, shortcut, null
            );
        }
    }

    internal sealed class SetupForm : Form
    {
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(
            IntPtr hwnd, int attribute, ref int value, int size
        );

        private readonly Label _status;
        private readonly Label _path;
        private readonly Button _action;
        private readonly ProgressBar _progress;
        private bool _installed;

        public SetupForm()
        {
            Text = "Установка TradeSphere";
            ClientSize = new Size(540, 404);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(2, 6, 4);
            ForeColor = Color.FromArgb(207, 232, 214);
            Font = new Font("Segoe UI", 9f);
            try
            {
                Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            }
            catch
            {
                // optional
            }

            Label title = new Label();
            title.Text = "Установить TradeSphere";
            title.Font = new Font("Segoe UI", 17f, FontStyle.Bold);
            title.ForeColor = Color.FromArgb(239, 255, 245);
            title.BackColor = Color.Transparent;
            title.AutoSize = true;
            title.Location = new Point(24, 132);
            Controls.Add(title);

            Label subtitle = new Label();
            subtitle.Text = "AI-терминал трейдера: графики, сигналы и анализ рынка.";
            subtitle.Font = new Font("Segoe UI", 9f);
            subtitle.ForeColor = Color.FromArgb(142, 172, 155);
            subtitle.BackColor = Color.Transparent;
            subtitle.AutoSize = true;
            subtitle.Location = new Point(26, 172);
            Controls.Add(subtitle);

            Label feature = new Label();
            feature.Text = "Будут созданы ярлыки на рабочем столе и в меню «Пуск».";
            feature.Font = new Font("Segoe UI", 9f);
            feature.ForeColor = Color.FromArgb(142, 172, 155);
            feature.BackColor = Color.Transparent;
            feature.AutoSize = true;
            feature.Location = new Point(26, 194);
            Controls.Add(feature);

            _path = new Label();
            _path.Text = "Папка: " + Installer.InstallDir;
            _path.Font = new Font("Consolas", 8f);
            _path.ForeColor = Color.FromArgb(77, 107, 86);
            _path.BackColor = Color.Transparent;
            _path.AutoSize = false;
            _path.Location = new Point(26, 224);
            _path.Size = new Size(488, 20);
            Controls.Add(_path);

            _progress = new ProgressBar();
            _progress.Style = ProgressBarStyle.Marquee;
            _progress.MarqueeAnimationSpeed = 28;
            _progress.Location = new Point(26, 256);
            _progress.Size = new Size(488, 6);
            _progress.Visible = false;
            Controls.Add(_progress);

            _status = new Label();
            _status.Text = "Нажмите «Установить», чтобы продолжить.";
            _status.Font = new Font("Segoe UI", 9f);
            _status.ForeColor = Color.FromArgb(0, 168, 76);
            _status.BackColor = Color.Transparent;
            _status.AutoSize = false;
            _status.Location = new Point(26, 270);
            _status.Size = new Size(488, 20);
            Controls.Add(_status);

            _action = new Button();
            _action.Text = "УСТАНОВИТЬ";
            _action.Font = new Font("Segoe UI", 10f, FontStyle.Bold);
            _action.FlatStyle = FlatStyle.Flat;
            _action.FlatAppearance.BorderSize = 0;
            _action.BackColor = Color.FromArgb(0, 255, 102);
            _action.ForeColor = Color.FromArgb(2, 16, 7);
            _action.Cursor = Cursors.Hand;
            _action.Location = new Point(26, 304);
            _action.Size = new Size(488, 48);
            _action.Click += OnActionClick;
            Controls.Add(_action);

            Label hint = new Label();
            hint.Text = "Установка не затрагивает другие программы. Удалить можно через «Приложения» Windows.";
            hint.Font = new Font("Segoe UI", 7.5f);
            hint.ForeColor = Color.FromArgb(77, 107, 86);
            hint.BackColor = Color.Transparent;
            hint.AutoSize = false;
            hint.TextAlign = ContentAlignment.MiddleCenter;
            hint.Location = new Point(26, 362);
            hint.Size = new Size(488, 24);
            Controls.Add(hint);

            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            try
            {
                int enabled = 1;
                DwmSetWindowAttribute(Handle, 20, ref enabled, sizeof(int));
                DwmSetWindowAttribute(Handle, 19, ref enabled, sizeof(int));
            }
            catch
            {
                // тёмный заголовок поддерживается не везде
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            Rectangle header = new Rectangle(0, 0, Width, 112);
            using (LinearGradientBrush brush = new LinearGradientBrush(
                header,
                Color.FromArgb(8, 36, 18),
                Color.FromArgb(2, 6, 4),
                LinearGradientMode.Horizontal
            ))
            {
                e.Graphics.FillRectangle(brush, header);
            }
            using (Pen pen = new Pen(Color.FromArgb(0, 168, 76), 1f))
            {
                e.Graphics.DrawLine(pen, 0, 111, Width, 111);
            }

            DrawLogo(e.Graphics, 24, 24, 64);

            using (Font brand = new Font("Segoe UI", 22f, FontStyle.Bold))
            using (SolidBrush green = new SolidBrush(Color.FromArgb(0, 255, 102)))
            using (Font small = new Font("Segoe UI", 9f))
            using (SolidBrush dim = new SolidBrush(Color.FromArgb(142, 172, 155)))
            {
                e.Graphics.DrawString("TRADESPHERE", brand, green, 102, 28);
                e.Graphics.DrawString(
                    "AI TRADING TERMINAL · WEB APP", small, dim, 104, 68
                );
            }
        }

        private static void DrawLogo(Graphics graphics, int x, int y, int size)
        {
            float scale = size / 64f;
            RectangleF ring = new RectangleF(
                x + 12 * scale, y + 10 * scale, 40 * scale, 40 * scale
            );
            using (Pen glow = new Pen(Color.FromArgb(45, 0, 255, 102), 7f * scale))
            using (Pen edge = new Pen(Color.FromArgb(0, 255, 102), 2.2f * scale))
            using (Pen orbit = new Pen(Color.FromArgb(130, 0, 255, 102), 1f * scale))
            using (SolidBrush core = new SolidBrush(Color.FromArgb(0, 255, 102)))
            {
                graphics.DrawEllipse(glow, ring);
                graphics.DrawEllipse(edge, ring);
                graphics.DrawEllipse(
                    orbit,
                    x + 17 * scale, y + 24 * scale,
                    30 * scale, 12 * scale
                );
                graphics.DrawEllipse(
                    orbit,
                    x + 23 * scale, y + 17 * scale,
                    12 * scale, 30 * scale
                );
                graphics.FillEllipse(
                    core,
                    x + 29 * scale, y + 27 * scale,
                    6 * scale, 6 * scale
                );
            }

            using (Pen green = new Pen(Color.FromArgb(0, 255, 102), 2.4f * scale))
            using (Pen red = new Pen(Color.FromArgb(255, 77, 94), 2.4f * scale))
            {
                graphics.DrawLine(green, x + 20 * scale, y + 50 * scale, x + 20 * scale, y + 58 * scale);
                graphics.FillRectangle(Brushes.LimeGreen, x + 17 * scale, y + 52 * scale, 6 * scale, 4 * scale);
                graphics.DrawLine(green, x + 28 * scale, y + 47 * scale, x + 28 * scale, y + 57 * scale);
                graphics.FillRectangle(Brushes.LimeGreen, x + 25 * scale, y + 49 * scale, 6 * scale, 5 * scale);
                graphics.DrawLine(red, x + 36 * scale, y + 50 * scale, x + 36 * scale, y + 58 * scale);
                graphics.FillRectangle(Brushes.IndianRed, x + 33 * scale, y + 52 * scale, 6 * scale, 4 * scale);
                graphics.DrawLine(green, x + 44 * scale, y + 46 * scale, x + 44 * scale, y + 56 * scale);
                graphics.FillRectangle(Brushes.LimeGreen, x + 41 * scale, y + 48 * scale, 6 * scale, 5 * scale);
            }
        }

        private void OnActionClick(object sender, EventArgs e)
        {
            if (_installed)
            {
                Installer.Launch();
                Close();
                return;
            }
            _action.Enabled = false;
            _progress.Visible = true;
            _status.Text = "Подготовка…";
            Application.DoEvents();
            try
            {
                Installer.Install(delegate(string message)
                {
                    _status.Text = message;
                    Application.DoEvents();
                });
                _installed = true;
                _progress.Visible = false;
                _status.Text = "Готово. Ярлык TradeSphere создан на рабочем столе и в меню «Пуск».";
                _action.Text = "ЗАПУСТИТЬ TRADESPHERE";
                _action.Enabled = true;
            }
            catch (Exception ex)
            {
                _progress.Visible = false;
                _status.Text = "Ошибка установки";
                _action.Text = "ПОВТОРИТЬ";
                _action.Enabled = true;
                MessageBox.Show(
                    this,
                    "Не удалось установить TradeSphere.\n\n" + ex.Message,
                    "Ошибка",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }
    }
}
