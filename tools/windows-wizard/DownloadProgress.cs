// Compose emits a stream of events, sometimes for several layers at once.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Web.Script.Serialization;

internal sealed class DownloadProgress
{
    readonly Dictionary<string,long> layers = new Dictionary<string,long>();
    readonly JavaScriptSerializer parser = new JavaScriptSerializer();
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly object gate = new object();
    readonly Dictionary<string,long> sizes;
    readonly HashSet<string> cached = new HashSet<string>();

    internal DownloadProgress(Dictionary<string,long> sizes = null)
    {
        this.sizes = sizes ?? new Dictionary<string,long>();
    }

    internal static Dictionary<string,long> SizesFor(string json, string component, string architecture)
    {
        var catalog = new JavaScriptSerializer().Deserialize<Dictionary<string,Dictionary<string,Dictionary<string,long>>>>(json);
        Dictionary<string,Dictionary<string,long>> platforms;
        Dictionary<string,long> layers;
        return catalog.TryGetValue(component, out platforms) && platforms.TryGetValue(architecture, out layers)
            ? layers : null;
    }

    long changedAt;
    string phase = "prepare";

    internal int IdleSeconds {
        get { lock (gate) return (int)((clock.ElapsedMilliseconds - changedAt) / 1000); }
    }

    internal void Observe(string line)
    {
        if (String.IsNullOrEmpty(line) || line[0] != '{') return;
        lock (gate) {
            Dictionary<string,object> obj;
            try { obj = parser.Deserialize<Dictionary<string,object>>(line); }
            catch (ArgumentException) { return; }
            catch (InvalidOperationException) { return; }
            object id, text, current;
            if (obj == null || !obj.TryGetValue("id",out id) || !(id is string) ||
                !obj.TryGetValue("text",out text)) return;
            string next = phase;
            switch (text as string) {
            case "Pulling": case "Pulling fs layer": case "Downloading":
                if (phase == "prepare") next = "download";
                break;
            case "Pulled": case "Creating": case "Created": case "Recreate":
            case "Recreated": case "Starting": case "Started": case "Running":
                next = "start";
                break;
            }
            string layer = (string)id;
            if (layer.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase))
                layer = layer.Substring(7);
            if (layer.Length == 64 && layer.All(Uri.IsHexDigit))
                layer = layer.Substring(0, 12);
            string action = text as string;
            long expected;
            bool known = sizes.TryGetValue(layer, out expected);
            bool changed = next != phase;
            if (action == "Already exists" && known) changed |= cached.Add(layer);
            if (action == "Downloading" || action == "Pulling fs layer") {
                cached.Remove(layer);
            }
            phase = next;
            // Extracting reports uncompressed bytes. Never add those to network bytes.
            long bytes, previous;
            if ((text as string) == "Downloading" && obj.TryGetValue("current",out current) &&
                Int64.TryParse(Convert.ToString(current),out bytes) && bytes > 0 &&
                (!layers.TryGetValue(layer,out previous) || bytes > previous)) {
                layers[layer] = bytes;
                changed = true;
            }
            // A final download event may be coalesced before extraction starts.
            if (action == "Download complete" && known && !cached.Contains(layer)) layers[layer] = expected;
            if (changed || (text as string) == "Download complete" || (text as string) == "Pull complete" || (text as string) == "Extracting")
                changedAt = clock.ElapsedMilliseconds;
        }
    }

    internal void Snapshot(out string stage, out long bytes, out long total, out int seconds, out int idle)
    {
        lock (gate) {
            stage = phase;
            bytes = layers.Values.Sum();
            // The package pins the image digest. Docker can also report transfers for
            // manifests and configuration, which aren't filesystem layers in its catalog.
            // Keep the image estimate when these events arrive.
            long estimate = sizes.Where(item => !cached.Contains(item.Key)).Sum(item => item.Value);
            total = sizes.Count == 0 ? 0 : Math.Max(estimate, bytes);
            seconds = (int)clock.Elapsed.TotalSeconds;
            idle = IdleSeconds;
        }
    }
}
