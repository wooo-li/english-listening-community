// A native, per-user installer. Docker credentials and MA passwords never enter this process.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup : Form
{
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CuckooCue");
    static readonly string Requests = Path.Combine(Home, "requests");
    static readonly string Programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
    static readonly string[] DockerRoots = {
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Docker", "Docker"),
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "DockerDesktop")
    };
    const string DesktopPipe = "--host npipe:////./pipe/dockerDesktopLinuxEngine ";
    const string DefaultPipe = "--host npipe:////./pipe/docker_engine ";
    string pipe = DesktopPipe;
    string Project { get { return pipe + "compose --project-name cuckoocue-windows --env-file ports.env -f compose.yaml "; } }
    readonly Label heading = new Label(), description = new Label();
    readonly Button primary = new Button();
    readonly LinkLabel reopen = new LinkLabel();
    readonly LinkLabel openEdge = new LinkLabel();
    static readonly string EdgePreference = Path.Combine(Home, "use-edge");
    static readonly string Edge = new[] {Environment.SpecialFolder.ProgramFilesX86, Environment.SpecialFolder.ProgramFiles}
        .Select(folder => Path.Combine(Environment.GetFolderPath(folder), @"Microsoft\Edge\Application\msedge.exe"))
        .FirstOrDefault(File.Exists);
    bool controlReady;
    readonly ComboBox language = new ComboBox();
    readonly ProgressBar progress = new ProgressBar();
    readonly System.Windows.Forms.Timer prerequisite = new System.Windows.Forms.Timer { Interval=3000 };
    [DllImport("kernel32.dll")] static extern bool IsWow64Process2(IntPtr process, out ushort guest, out ushort native);
    static string DockerDownload()
    {
        ushort guest, native;
        if (IsWow64Process2(Process.GetCurrentProcess().Handle,out guest,out native)) {
            string arch=native==0xaa64 ? "arm64" : native==0x8664 ? "amd64" : null;
            if (arch!=null) return "https://desktop.docker.com/win/main/"+arch+"/Docker%20Desktop%20Installer.exe";
        }
        return "https://docs.docker.com/desktop/setup/install/windows-install/";
    }
    string docker, root, origin, key;
    bool busy, missing, zh = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
    string T(string cn, string en) { return zh ? cn : en; }

    Setup()
    {
        SuspendLayout();
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScroll = true;
        ClientSize = new Size(530, 298);
        MinimumSize = new Size(480, 300);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(252, 248, 239);
        Font = new Font("Segoe UI", 10);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        var brand = new Label { Text = "CuckooCue", AutoSize = true, ForeColor = Color.Sienna, Font = new Font(Font, FontStyle.Bold), Anchor = AnchorStyles.Left, Margin = Padding.Empty };
        language.DropDownStyle = ComboBoxStyle.DropDownList;
        language.Items.AddRange(new object[]{"简体中文","English"});
        language.Width = 122;
        language.Anchor = AnchorStyles.Right;
        language.Margin = Padding.Empty;
        language.SelectedIndex = zh ? 0 : 1;
        language.SelectedIndexChanged += delegate { zh = language.SelectedIndex == 0; Welcome(); };
        heading.Font = new Font("Segoe UI", 17, FontStyle.Bold);
        foreach (var label in new[] {heading, description}) {
            label.AutoSize = true;
            label.Dock = DockStyle.Fill;
        }
        heading.Margin = new Padding(0, 18, 0, 6);
        description.Margin = new Padding(0, 0, 0, 14);
        primary.AutoSize = true;
        primary.MinimumSize = new Size(240, 43);
        primary.Margin = new Padding(0, 0, 12, 0);
        primary.BackColor = Color.Sienna;
        primary.ForeColor = Color.White;
        primary.FlatStyle = FlatStyle.Flat;
        primary.Click += async delegate { await Advance(); };
        progress.Dock = DockStyle.Top;
        progress.Height = 6;
        progress.Margin = new Padding(0, 0, 0, 8);
        progress.Style = ProgressBarStyle.Marquee;
        progress.Visible = false;
        reopen.Margin = new Padding(0, 10, 0, 0); reopen.AutoSize = true; reopen.Visible = false;
        reopen.LinkClicked += delegate { OpenPage(); };
        openEdge.Margin = new Padding(0, 6, 0, 0); openEdge.AutoSize = true; openEdge.Visible = false;
        openEdge.LinkClicked += delegate {
            try {
                LaunchEdge();
                Atomic(EdgePreference, new byte[0]);
                if (controlReady) Close();
            } catch (Exception) {
                description.Text=T("无法打开 Microsoft Edge，请检查浏览器安装。","Microsoft Edge could not open. Check your browser installation.");
            }
        };
        var layout = new TableLayoutPanel {
            Dock = DockStyle.Top, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(24, 16, 24, 16), ColumnCount = 2, RowCount = 6
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        for (int i = 0; i < layout.RowCount; i++) layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.Controls.Add(brand, 0, 0);
        layout.Controls.Add(language, 1, 0);
        var actions = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
        actions.Controls.Add(primary);
        actions.Controls.Add(reopen);
        int row = 1;
        foreach (var control in new Control[] {heading, description, progress, actions, openEdge}) {
            layout.Controls.Add(control, 0, row++);
            layout.SetColumnSpan(control, 2);
        }
        Controls.Add(layout);
        AcceptButton = primary;
        prerequisite.Tick += async delegate {
            if (!busy && InstalledDockerRoot() != null) {
                prerequisite.Stop(); missing=false; await Advance();
            }
        };
        FormClosed += delegate { prerequisite.Dispose(); };
        Welcome();
        ResumeLayout(true);
        Shown += async delegate { if (IsInstalled()) await Advance(); };
    }

    static string InstalledDockerRoot()
    {
        string candidate = DockerRoots.FirstOrDefault(path =>
            File.Exists(Path.Combine(path, "Docker Desktop.exe")) &&
            File.Exists(Path.Combine(path, "resources", "bin", "docker.exe")));
        if (candidate == null) return null;
        // Docker unpacks both programs before registering its backend. Starting it
        // during that interval opens a registry error instead of the welcome screen.
        foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine }) {
            foreach (string subkey in new[] { @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Docker Desktop", @"SOFTWARE\Docker Inc.\Docker Desktop" }) {
                using (var entry = hive.OpenSubKey(subkey)) {
                    if (entry != null) return candidate;
                }
            }
        }
        return null;
    }
    bool IsInstalled() { return String.Equals(Application.ExecutablePath, Path.Combine(Home,"CuckooCue.exe"), StringComparison.OrdinalIgnoreCase); }
    void Welcome()
    {
        Text = T("布谷铃安装向导","CuckooCue Setup");
        heading.Text = T("在这台电脑上使用布谷铃","Listen with CuckooCue on this PC");
        description.Text = T("安装后从开始菜单打开布谷铃，在浏览器中选择音乐服务，创建家庭账号。","Open CuckooCue from Start, then choose your music service and create your household account in the browser.");
        primary.Text = IsInstalled() ? T("打开布谷铃","Open CuckooCue") : T("安装并打开","Install and open");
        missing = false;
    }
    void State(string title, string message) { heading.Text = title; description.Text = message; }
    static void Open(string target) { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
    static byte[] Resource(string name)
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
        using (var bytes = new MemoryStream()) { stream.CopyTo(bytes); return bytes.ToArray(); }
    }
    static void Atomic(string path, byte[] bytes)
    {
        if (File.Exists(path) && File.ReadAllBytes(path).SequenceEqual(bytes)) return;
        string tmp = path + ".new";
        File.WriteAllBytes(tmp, bytes);
        if (File.Exists(path)) File.Replace(tmp, path, null); else File.Move(tmp, path);
    }
    void Install()
    {
        Directory.CreateDirectory(Requests);
        string exe = Path.Combine(Home, "CuckooCue.exe");
        if (!IsInstalled()) Atomic(exe, File.ReadAllBytes(Application.ExecutablePath));
        foreach (string file in new[]{"compose.yaml","music-base.yaml","wizard.py","NOTICE.txt"})
            Atomic(Path.Combine(Home,file), Resource(file));
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        foreach (string name in Edge==null ? new[]{"CuckooCue"} : new[]{"CuckooCue","CuckooCue (Microsoft Edge)"}) {
            dynamic shortcut = shell.CreateShortcut(Path.Combine(Programs,name+".lnk"));
            shortcut.TargetPath = exe; shortcut.WorkingDirectory = Home; shortcut.IconLocation = exe + ",0";
            shortcut.Arguments = name=="CuckooCue" ? "" : "--edge";
            shortcut.Save();
        }
        string keyFile = Path.Combine(Requests,"launch.key");
        if (!File.Exists(keyFile)) Atomic(keyFile, Encoding.ASCII.GetBytes(Guid.NewGuid().ToString("N") + Guid.NewGuid().ToString("N")));
        key = File.ReadAllText(keyFile).Trim();
    }
    void ConfigurePorts()
    {
        // WSL can reserve new Windows port ranges when the engine first starts.
        // Allocate only after engine readiness, then reuse this instance's ports.
        string ports = Path.Combine(Home,"ports.env");
        if (!File.Exists(ports))
        {
            var listeners = Enumerable.Range(0,3).Select(i => new TcpListener(IPAddress.Loopback,0)).ToArray();
            try {
                foreach (var l in listeners) l.Start();
                var values = listeners.Select(l => ((IPEndPoint)l.LocalEndpoint).Port).ToArray();
                string address = NetworkInterface.GetAllNetworkInterfaces()
                    .Where(n => n.OperationalStatus == OperationalStatus.Up && n.GetIPProperties().GatewayAddresses.Any(g => g.Address.AddressFamily == AddressFamily.InterNetwork))
                    .SelectMany(n => n.GetIPProperties().UnicastAddresses).Select(u => u.Address).FirstOrDefault(IsHomeAddress)?.ToString();
                string settings = String.Format("CC_CONTROL_PORT={0}\nCC_MA_BROWSER_PORT={1}\nCC_STREAM_PORT={2}\nCC_STREAM_BIND={3}\nCC_STREAM_IP={4}\n",
                    values[0], values[1], values[2], address ?? "127.0.0.1", address ?? "");
                Atomic(ports, Encoding.ASCII.GetBytes(settings));
            } finally { foreach (var l in listeners) l.Stop(); }
        }
        int port = Int32.Parse(File.ReadLines(ports).Single(s => s.StartsWith("CC_CONTROL_PORT=")).Split('=')[1]);
        origin = "http://127.0.0.1:" + port;
    }
    static bool IsHomeAddress(IPAddress ip)
    {
        if (ip.AddressFamily != AddressFamily.InterNetwork) return false;
        byte[] a = ip.GetAddressBytes();
        return a[0]==10 || (a[0]==192 && a[1]==168) || (a[0]==172 && a[1]>=16 && a[1]<=31);
    }
    static async Task<string> Run(string binary, string args, int seconds, string input=null)
    {
        var start = new ProcessStartInfo(binary,args) { UseShellExecute=false, CreateNoWindow=true,
            WorkingDirectory=Home, RedirectStandardOutput=true, RedirectStandardError=true, RedirectStandardInput=input!=null };
        foreach (string name in new[]{"DOCKER_CONTEXT","DOCKER_HOST","CC_CONTROL_PORT","CC_MA_BROWSER_PORT","CC_STREAM_PORT","CC_STREAM_BIND","CC_STREAM_IP"})
            start.EnvironmentVariables.Remove(name);
        using (var p = Process.Start(start))
        {
            var output = p.StandardOutput.ReadToEndAsync();
            var errors = p.StandardError.ReadToEndAsync();
            if (input!=null) { await p.StandardInput.WriteLineAsync(input); p.StandardInput.Close(); }
            if (!await Task.Run(() => p.WaitForExit(seconds * 1000))) {
                try { p.Kill(); } catch (InvalidOperationException) {}
                throw new TimeoutException();
            }
            string stdout = await output, error = await errors;
            if (p.ExitCode != 0) throw new IOException(error.Length > 0 ? error : "Command failed.");
            return stdout.Trim();
        }
    }
    async Task Discover()
    {
        string result="";
        try {
            string ps=Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe");
            string script=Encoding.UTF8.GetString(Resource("discover.ps1"));
            result=await Run(ps,"-NoProfile -NonInteractive -Command -",60,script+"\n");
        } catch (Exception) { /* The browser also offers a manual address. */ }
        Atomic(Path.Combine(Requests,"discovered.txt"),Encoding.UTF8.GetBytes(result));
    }
    async Task<bool> Healthy(string path, string expected)
    {
        try {
            var req=(HttpWebRequest)WebRequest.Create(origin+path);
            req.Proxy=null; req.AllowAutoRedirect=false; req.Timeout=1500;
            using(var response=await Task.Run(() => req.GetResponse()))
            using(var reader=new StreamReader(response.GetResponseStream())) return (await reader.ReadToEndAsync()).Contains(expected);
        } catch(WebException) { return false; }
    }
    string PageUrl { get { return controlReady ? origin + "/" : origin + "/launch/" + key + (zh?"?lang=zh":"?lang=en"); } }
    void LaunchEdge() { Process.Start(new ProcessStartInfo(Edge, PageUrl) { UseShellExecute=false }); }
    void OpenPage()
    {
        openEdge.Text=T("使用 Microsoft Edge 打开","Open in Microsoft Edge");
        openEdge.Visible=Edge!=null;
        if (Edge!=null && (File.Exists(EdgePreference) || Environment.GetCommandLineArgs().Contains("--edge"))) {
            try { LaunchEdge(); Atomic(EdgePreference,new byte[0]); return; } catch (System.ComponentModel.Win32Exception) { }
        }
        try { Open(PageUrl); } catch (System.ComponentModel.Win32Exception) { if (Edge==null) throw; }
    }
    async Task Advance()
    {
        if (busy) return;
        if (missing) {
            Open(DockerDownload());
            description.Text=T("打开下载的 Docker Desktop 安装包，按提示完成安装。布谷铃会自动继续。","Open the downloaded Docker Desktop installer and follow its prompts. CuckooCue will continue automatically.");
            prerequisite.Start(); missing=false; primary.Text=T("已安装，继续","Continue after installing"); return;
        }
        busy=true; primary.Enabled=language.Enabled=false; progress.Visible=true;
        try {
            Install();
            root=InstalledDockerRoot();
            if (root==null) {
                missing=true; State(T("先准备运行组件","One more thing to install"),T("布谷铃需要 Docker Desktop。点击下方按钮从 Docker 官网下载。","CuckooCue needs Docker Desktop. Use the button below to download it from Docker."));
                primary.Text=T("获取 Docker Desktop","Get Docker Desktop"); return;
            }
            docker=Path.Combine(root,"resources","bin","docker.exe");
            State(T("正在启动布谷铃","Starting CuckooCue"),T("第一次需要下载一些文件。准备好后会自动打开浏览器。","The first launch downloads a few files. Your browser will open when everything is ready."));
            bool ready=false;
            for (int i=0;i<45;i++) {
                foreach (string local in new[]{DesktopPipe,DefaultPipe}) {
                    try { ready=await Run(docker,local+"info --format {{.OSType}}",4)=="linux"; } catch (Exception) {}
                    if (ready) { pipe=local; break; }
                }
                if (ready) break;
                if (i==0) {
                    string desktop=Path.Combine(root,"Docker Desktop.exe");
                    if(File.Exists(desktop)) Open(desktop);
                    description.Text=T("请在 Docker Desktop 中完成首次设置。布谷铃会在这里等你。","Complete the welcome screens in Docker Desktop. CuckooCue will continue here.");
                }
                await Task.Delay(2000);
            }
            if (!ready) throw new InvalidOperationException(T("请打开 Docker Desktop 并等待启动完成，再点重试。","Open Docker Desktop, let it finish starting, then choose Retry."));
            ConfigurePorts();
            description.Text=T("首次下载可能需要几分钟，请保持网络连接。","The first download can take a few minutes. Keep this PC connected.");
            await Run(docker, Project + "up -d listening-service",1200);
            string expected=Encoding.UTF8.GetString(Resource("version.txt")).Trim();
            if (await Run(docker, Project+"exec -T listening-service python -m listening --version",25)!=expected)
                throw new InvalidOperationException(T("程序版本不符，请重新下载安装包。","The version check failed. Download the installer again."));
            for(int i=0;i<60;i++) {
                if (await Healthy("/auth/status","configured")) {
                    controlReady=true;
                    OpenPage(); Close(); return;
                }
                if (await Healthy("/health","setup")) break;
                if (i==59) throw new TimeoutException();
                await Task.Delay(1000);
            }
            await Discover();
            OpenPage();
            reopen.Text=T("重新打开设置页","Reopen setup page"); reopen.Visible=true;
            State(T("在浏览器中继续","Continue in your browser"),T("选择家庭音乐服务并创建账号。设置完成前请保留此窗口。","Choose your music service and create your household account. Keep this window open until setup finishes."));
            while (!IsDisposed) {
                if (await Healthy("/auth/status","configured")) { Close(); return; }
                string request=Path.Combine(Requests,"install-music");
                if(File.Exists(request)) {
                    try { await Run(docker,Project+"up -d managed-ma identity",1200); File.Delete(request); }
                    catch(Exception) { File.Delete(request); File.WriteAllText(Path.Combine(Requests,"failed"),""); throw; }
                }
                await Task.Delay(1000);
            }
        } catch(Exception err) {
            if (!IsDisposed) {
                string message = err is InvalidOperationException ? err.Message : T("请确认 Docker Desktop 已启动，电脑可以连接网络，再点重试。","Check that Docker Desktop is running and your PC is online, then retry.");
                State(T("暂时无法继续","Setup needs your attention"),message);
                primary.Text=T("重试","Retry");
            }
        } finally { if(!IsDisposed){busy=false; reopen.Visible=false; primary.Enabled=true; language.Enabled=!controlReady; progress.Visible=false;} }
    }
    [STAThread] static void Main()
    {
        Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        using(var mutex=new Mutex(true,@"Local\CuckooCue.Windows.Setup",out first)) {
            if (first) Application.Run(new Setup());
            else MessageBox.Show(CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="zh"?"布谷铃安装向导已经打开，请切换到该窗口。":"CuckooCue Setup is already open. Switch to its window.","CuckooCue");
        }
    }
}
