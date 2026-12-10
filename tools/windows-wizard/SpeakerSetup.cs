// Per-user launcher for the offline speaker wizard. The receiver keeps its pairing
// and logon task in a separate directory managed by DesktopInstall.
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Forms;

internal static class SpeakerSetup
{
    [STAThread]
    private static int Main()
    {
        try
        {
            var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                    "CuckooCue", "SpeakerSetup");
            Directory.CreateDirectory(root);
            using (var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("speaker.zip"))
            using (var sha = SHA256.Create())
            {
                string hash = BitConverter.ToString(sha.ComputeHash(payload)).Replace("-", "");
                var install = Path.Combine(root, hash);
                if (!Directory.Exists(install))
                {
                    var staging = Path.Combine(root, Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(staging);
                    try
                    {
                        payload.Position = 0;
                        using (var archive = new ZipArchive(payload, ZipArchiveMode.Read, true))
                            archive.ExtractToDirectory(staging);
                        try { Directory.Move(staging, install); }
                        catch (IOException) { if (!Directory.Exists(install)) throw; }
                    }
                    finally { if (Directory.Exists(staging)) Directory.Delete(staging, true); }
                }
                Process.Start(new ProcessStartInfo {
                    FileName = Path.Combine(install, "runtime", "pythonw.exe"),
                    Arguments = "\"" + Path.Combine(install, "app", "desktop_receiver_installer.py") + "\"",
                    WorkingDirectory = install,
                    UseShellExecute = false
                });
            }
            return 0;
        }
        catch (Exception error)
        {
            bool chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
            MessageBox.Show((chinese ? "无法打开扬声器安装向导。" : "Could not open speaker setup.") +
                            Environment.NewLine + error.Message, "CuckooCue", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
