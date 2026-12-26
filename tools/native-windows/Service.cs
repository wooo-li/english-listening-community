using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

// ServiceBase only offers the late shutdown notification. Console children
// may already have exited by then, before the server can save its progress.
sealed class Preview {
    const string Name = "CuckooCuePreview";
    static readonly string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "CuckooCue Preview");
    const int AcceptStop = 1, AcceptPreShutdown = 0x100;
    const int StartPending = 2, StopPending = 3, Running = 4, Stopped = 1;
    const int Stop = 1, Interrogate = 4, PreShutdown = 15;
    const int NotImplemented = 120;
    readonly ManualResetEvent stopping = new ManualResetEvent(false);
    readonly ManualResetEvent exited = new ManualResetEvent(false);
    int reason;

    [StructLayout(LayoutKind.Sequential)]
    struct Status {
        public int type, state, accepted, exitCode, serviceExit, checkpoint, wait;
    }
    delegate void Entry(int argc, IntPtr argv);
    delegate int Handler(int control, int eventType, IntPtr eventData, IntPtr context);
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct ServiceEntry {
        public string name;
        public Entry entry;
    }
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool StartServiceCtrlDispatcher([In] ServiceEntry[] services);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr RegisterServiceCtrlHandlerEx(string name, Handler callback, IntPtr context);
    [DllImport("advapi32.dll", SetLastError=true)]
    static extern bool SetServiceStatus(IntPtr handle, ref Status status);

    internal int Control(int control, int eventType, IntPtr eventData, IntPtr context) {
        if (control == Interrogate) return 0;
        if (control != Stop && control != PreShutdown) return NotImplemented;
        Interlocked.CompareExchange(ref reason, control, 0);
        stopping.Set();
        return 0;
    }

    internal void RunChild(Action<int,int,int> report) {
        File.Delete(Path.Combine(root,"stop.request"));
        File.Delete(Path.Combine(root,"open.url"));
        using (var child = new Process()) {
            child.StartInfo = new ProcessStartInfo(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"server.exe"),
                "--installed-service \""+root+"\"") { WorkingDirectory=root, UseShellExecute=false, CreateNoWindow=true };
            child.EnableRaisingEvents = true;
            child.Exited += delegate { exited.Set(); };
            child.Start();
            report(Running, AcceptStop | AcceptPreShutdown, 0);
            if (WaitHandle.WaitAny(new WaitHandle[] { stopping, exited }) != 0)
                throw new InvalidOperationException("Unexpected server exit");

            bool shutdown = reason == PreShutdown;
            report(StopPending, 0, shutdown ? 10000 : 45000);
            File.WriteAllText(Path.Combine(root,"stop.request"),"stop");
            if (!child.WaitForExit(shutdown ? 9000 : 35000)) {
                if (shutdown) throw new TimeoutException("Pre-shutdown timeout");
                using (Process p=Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),
                        "/PID "+child.Id+" /T /F") {UseShellExecute=false,CreateNoWindow=true})) p.WaitForExit(5000);
                throw new TimeoutException("Server did not stop");
            }
            if (child.ExitCode != 0) throw new InvalidOperationException("Server stop failed");
        }
    }

    void Start(int argc, IntPtr argv) {
        Handler handler = Control;
        IntPtr handle = RegisterServiceCtrlHandlerEx(Name, handler, IntPtr.Zero);
        if (handle == IntPtr.Zero) Environment.Exit(1);
        Action<int,int,int> report = (state, accepted, wait) => {
            var status = new Status { type=0x10, state=state, accepted=accepted, wait=wait, checkpoint=wait>0 ? 1 : 0 };
            if (!SetServiceStatus(handle, ref status)) throw new Win32Exception();
        };
        try {
            report(StartPending, 0, 10000);
            RunChild(report);
            report(Stopped, 0, 0);
        } catch (Exception) {
            // Keep the existing SCM recovery policy for an actual failure.
            Environment.Exit(1);
        } finally {
            GC.KeepAlive(handler);
        }
    }
    static int Main() {
        var service = new Preview();
        var table = new ServiceEntry[] { new ServiceEntry { name=Name, entry=service.Start }, new ServiceEntry() };
        bool ok = StartServiceCtrlDispatcher(table);
        GC.KeepAlive(table);
        return ok ? 0 : 1;
    }
}
