using System;
using System.Diagnostics;
using System.IO;
using System.ServiceProcess;
using System.Threading;

sealed class Preview : ServiceBase {
    static readonly string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "CuckooCue Preview");
    Process child;
    volatile bool stopping;
    public Preview() { ServiceName="CuckooCuePreview"; CanShutdown=true; }
    protected override void OnStart(string[] args) {
        File.Delete(Path.Combine(root,"stop.request"));
        File.Delete(Path.Combine(root,"open.url"));
        child = new Process {
            StartInfo = new ProcessStartInfo(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"server.exe"),
                "--installed-service \""+root+"\"") { WorkingDirectory=root, UseShellExecute=false, CreateNoWindow=true }
        };
        child.Start();
        ThreadPool.QueueUserWorkItem(delegate {
            child.WaitForExit();
            if (!stopping) Environment.Exit(1);
        });
    }
    protected override void OnStop() { StopChild(stopPending: true); }
    protected override void OnShutdown() { StopChild(stopPending: false); }
    void StopChild(bool stopPending) {
        stopping=true;
        File.WriteAllText(Path.Combine(root,"stop.request"),"stop");
        // ServiceBase does not enter STOP_PENDING for a system shutdown.
        if (stopPending) RequestAdditionalTime(45000);
        if (!child.WaitForExit(35000)) {
            using (Process p=Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),
                    "/PID "+child.Id+" /T /F") {UseShellExecute=false,CreateNoWindow=true})) p.WaitForExit(5000);
        }
    }
    static void Main() { ServiceBase.Run(new Preview()); }
}
