using System;
using System.IO;
using System.Threading;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Windows.Forms;

class Open {
    static string Endpoint() {
        var info = new ProcessStartInfo(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "server.exe"), "--open-url");
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardOutput = true;
        using (var p = Process.Start(info)) {
            if (!p.WaitForExit(30000) || p.ExitCode != 0) return "";
            string url = p.StandardOutput.ReadToEnd().Trim();
            return Regex.IsMatch(url, @"\Ahttp://127\.0\.0\.1:[0-9]{1,5}/\z") ? url : "";
        }
    }
    [STAThread] static void Main(string[] args) {
        string common = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
        string path = Path.Combine(common, "CuckooCue Preview", "open.url");
        string endpoint = Path.Combine(common, "CuckooCue Preview Public", "endpoint.json");
        try {
            if (File.Exists(endpoint)) {
                string url = Endpoint();
                if (url != "") {
                    Process.Start(new ProcessStartInfo(url) {UseShellExecute=true});
                    return;
                }
            } else if (args.Length == 0) {
                Process.Start(new ProcessStartInfo(Application.ExecutablePath, "--setup") {Verb="runas",UseShellExecute=true});
                return;
            } else {
                for (int i=0; i<80; ++i) {
                    try {
                        string url = File.ReadAllText(path);
                        if (Regex.IsMatch(url, @"\Ahttp://127\.0\.0\.1:[0-9]{1,5}/(?:[A-Za-z0-9_-]{43}/)?\z")) {
                            Process.Start(new ProcessStartInfo(url) {UseShellExecute=true});
                            return;
                        }
                    } catch (IOException) {}
                    Thread.Sleep(500);
                }
            }
        } catch (Exception) {}
        MessageBox.Show("CuckooCue is not ready. Try again.\n布谷铃尚未就绪，请重试。");
    }
}
