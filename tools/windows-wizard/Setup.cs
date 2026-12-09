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
using System.Security.Cryptography;
using System.Text.RegularExpressions;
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
    static string NativeArchitecture()
    {
        ushort guest, native;
        if (!IsWow64Process2(Process.GetCurrentProcess().Handle,out guest,out native)) return "";
        return native==0xaa64 ? "arm64" : native==0x8664 ? "amd64" : "";
    }

    static string DockerDownload()
    {
        string arch = NativeArchitecture();
        if (arch.Length > 0) return "https://desktop.docker.com/win/main/"+arch+"/Docker%20Desktop%20Installer.exe";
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
    void EnableUpdateWorker()
    {
        byte[] bytes = Resource("CuckooCueUpdate.exe");
        string hash;
        using (var sha = SHA256.Create()) hash = BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "");
        string folder = Directory.CreateDirectory(Path.Combine(Home, "updater", hash)).FullName;
        string worker = Path.Combine(folder, "CuckooCueUpdate.exe");
        if (!File.Exists(worker)) Atomic(worker, bytes);
        string engine = pipe == DesktopPipe ? "dockerDesktopLinuxEngine" : "docker_engine";
        string args = "\"" + Home + "\" --docker-bin \"" + Path.GetDirectoryName(docker) + "\" --windows-engine " + engine;
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic shortcut = shell.CreateShortcut(Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.Startup), "CuckooCue Update.lnk"));
        shortcut.TargetPath = worker;
        shortcut.Arguments = args;
        shortcut.WorkingDirectory = Home;
        shortcut.Save();
        // The same per-installation lock also covers simultaneous logins/launches.
        if (!Process.GetProcessesByName("CuckooCueUpdate").Any(p => {
            try { return String.Equals(p.MainModule.FileName, worker, StringComparison.OrdinalIgnoreCase); }
            catch (System.ComponentModel.Win32Exception) { return false; }
            catch (InvalidOperationException) { return false; }
            finally { p.Dispose(); }
        })) Process.Start(new ProcessStartInfo(worker, args) { UseShellExecute = false, WorkingDirectory = Home });
    }
    string InstalledTarget()
    {
        string kit = Encoding.UTF8.GetString(Resource("version.txt")).Trim();
        string file = Path.Combine(Home, "ports.env");
        string[] lines = File.ReadAllLines(file);
        string pin = lines.LastOrDefault(s => s.StartsWith("EL_IMAGE=", StringComparison.Ordinal));
        if (pin == null) return kit;
        var match = Regex.Match(pin, @"^EL_IMAGE=ghcr\.io/wooo-li/cuckoocue:(\d+\.\d+\.\d+)@sha256:[a-f0-9]{64}$");
        if (!match.Success) throw new InvalidOperationException(T("安装记录中的镜像版本无效。","The saved image version is invalid."));
        if (new Version(match.Groups[1].Value) >= new Version(kit)) return match.Groups[1].Value;
        Atomic(file, Encoding.UTF8.GetBytes(String.Join("\n", lines.Where(s => s != pin)) + "\n"));
        return kit;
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
    static async Task<string> ReadEvents(StreamReader reader, Action<string> observe)
    {
        // Only keep the last diagnostic line. Layer streams can be very long.
        string line, last = "";
        while ((line = await reader.ReadLineAsync().ConfigureAwait(false)) != null) {
            observe(line);
            if (line.Length > 0) last = line;
        }
        return last;
    }
    static async Task<string> Run(string binary, string args, int seconds, string input=null, DownloadProgress download=null)
    {
        var start = new ProcessStartInfo(binary,args) { UseShellExecute=false, CreateNoWindow=true,
            WorkingDirectory=Home, RedirectStandardOutput=true, RedirectStandardError=true, RedirectStandardInput=input!=null };
        foreach (string name in new[]{"DOCKER_CONTEXT","DOCKER_HOST","CC_CONTROL_PORT","CC_MA_BROWSER_PORT","CC_STREAM_PORT","CC_STREAM_BIND","CC_STREAM_IP"})
            start.EnvironmentVariables.Remove(name);
        using (var p = Process.Start(start))
        {
            var output = download == null ? p.StandardOutput.ReadToEndAsync() : ReadEvents(p.StandardOutput, download.Observe);
            var errors = download == null ? p.StandardError.ReadToEndAsync() : ReadEvents(p.StandardError, download.Observe);
            if (input!=null) { await p.StandardInput.WriteLineAsync(input); p.StandardInput.Close(); }
            // Allow a slow download to finish while Docker keeps reporting activity.
            int wait = seconds;
            while (!await Task.Run(() => p.WaitForExit(wait * 1000))) {
                if (download != null && (wait = seconds - download.IdleSeconds) > 0) continue;
                try { p.Kill(); } catch (InvalidOperationException) {}
                throw new TimeoutException();
            }
            string stdout = await output, error = await errors;
            if (p.ExitCode != 0) throw new IOException(error.Length > 0 ? error : "Command failed.");
            return stdout.Trim();
        }
    }
    async Task StartServices(bool music)
    {
        var sizes = DownloadProgress.SizesFor(Encoding.UTF8.GetString(Resource("image-sizes.json")),
            music ? "music" : "app", NativeArchitecture());
        var download = new DownloadProgress(sizes);
        string product = music ? "Music Assistant" : T("布谷铃","CuckooCue");
        string file = Path.Combine(Requests,"music-progress");
        Action update = delegate {
            string stage; long bytes, total; int seconds, idle;
            download.Snapshot(out stage,out bytes,out total,out seconds,out idle);
            string verb = stage == "download" ? T("正在下载","Downloading ") :
                stage == "start" ? T("正在启动","Starting ") : T("正在准备","Preparing ");
            heading.Text = verb + (zh && music ? " " : "") + product;
            string detail = bytes > 0 ? T("已下载 ","Downloaded ") +
                (bytes < 100000 ? Math.Ceiling(bytes / 1000d).ToString(CultureInfo.InvariantCulture) + " kB" :
                 (bytes / 1000000d).ToString("0.0",CultureInfo.InvariantCulture) + " MB") + " · " : "";
            bool waitingForBytes = stage == "download" && bytes == 0;
            bool measured = stage == "download" && total > 0 && bytes > 0;
            progress.Style = measured ? ProgressBarStyle.Continuous : ProgressBarStyle.Marquee;
            if (waitingForBytes) {
                detail = (total > 0 ? String.Format(CultureInfo.InvariantCulture,
                    T("预计 {0:0.0} MB · ", "Estimated size: {0:0.0} MB · "), total / 1000000d) : "")
                    + T("正在等待 Docker 报告下载量 · ", "Waiting for Docker to report downloaded bytes · ");
            } else if (measured) {
                int percent = (int)(100M * bytes / total);
                progress.Value = percent;
                detail = String.Format(CultureInfo.InvariantCulture,
                    T("已下载 {0} / 预计 {1:0.0} MB（{2}） · ","Downloaded {0} / est. {1:0.0} MB ({2}) · "),
                    bytes < 100000 ? Math.Ceiling(bytes / 1000d).ToString(CultureInfo.InvariantCulture) + " kB"
                        : (bytes / 1000000d).ToString("0.0",CultureInfo.InvariantCulture),
                    total / 1000000d, percent == 0 ? "<1%" : percent + "%");
            }
            description.Text = detail + T("已用时 ","Elapsed ") +
                String.Format("{0}:{1:00}",seconds/60,seconds%60) + Environment.NewLine +
                (idle >= 60 && !waitingForBytes ? T("暂时没有新的进度。若一直没有变化，请检查网络和 Docker Desktop 的代理设置。",
                                "No new progress yet. If this continues, check your connection and Docker Desktop proxy settings.") :
                              T("请保持向导打开，准备好后会自动继续。","Keep setup open. It will continue automatically."));
            if (music) {
                // The browser and native window may use different languages.
                try { Atomic(file,Encoding.ASCII.GetBytes(String.Join(" ",stage,bytes,seconds,idle,total))); }
                catch (IOException) { /* Retry on the next tick if the browser is reading. */ }
            }
        };
        update();
        using (var timer = new System.Windows.Forms.Timer { Interval = 1000 }) {
            timer.Tick += delegate { if (!IsDisposed) update(); };
            timer.Start();
            string up = "up -d " + (music ? "managed-ma identity" : "listening-service");
            try {
                // Older Compose releases also work, with elapsed time only.
                string help = await Run(docker,pipe+"compose --help",15);
                if (help.IndexOf("json",StringComparison.OrdinalIgnoreCase) >= 0 &&
                    help.Contains("--progress"))
                    await Run(docker,Project+"--progress json "+up,1200,download:download);
                else
                    await Run(docker,Project+up,1200);
            } catch (Exception err) when (err is IOException || err is TimeoutException) {
                throw new InvalidOperationException(T("未能准备好","Could not prepare ") + product +
                    T("。请检查网络和 Docker Desktop 的代理设置，然后点「重试」。",
                      ". Check your connection and Docker Desktop proxy settings, then select Retry."), err);
            } finally {
                timer.Stop();
                progress.Style = ProgressBarStyle.Marquee;
                if (music) {
                    try { File.Delete(file); } catch (IOException) { /* The reader may still hold the last snapshot. */ }
                }
            }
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
            string expected = InstalledTarget();
            await StartServices(false);
            State(T("正在打开布谷铃","Opening CuckooCue"),T("正在检查服务。就绪后会打开控制页或首次设置页。","Checking the service before opening the controls or first-time setup."));
            if (await Run(docker, Project+"exec -T listening-service python -m listening --version",25)!=expected)
                throw new InvalidOperationException(T("程序版本不符，请重新下载安装包。","The version check failed. Download the installer again."));
            EnableUpdateWorker();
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
                    try { await StartServices(true); File.Delete(request);
                        State(T("在浏览器中继续","Continue in your browser"),T("音乐服务已启动。请在浏览器中继续设置。","The music service has started. Continue setup in your browser.")); }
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
