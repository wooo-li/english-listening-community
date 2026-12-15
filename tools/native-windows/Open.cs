using System;
using System.IO;
using System.Threading;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Windows.Forms;

class Open {
    [STAThread] static void Main() {
        string path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),
                                   "CuckooCue Preview", "open.url");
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
        MessageBox.Show("CuckooCue is not ready. Try again.\n布谷铃尚未就绪，请重试。");
    }
}
