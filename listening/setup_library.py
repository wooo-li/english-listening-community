"""Configure the shared audio folder in a newly managed Music Assistant."""
import time


def ensure_audio_provider(base, session, rpc):
    """Reuse the music provider for our shared mount, including on a setup retry."""
    def call(command, **args):
        return rpc(base + "/api", session, command, args)

    def await_form(step):
        end = time.monotonic() + 45
        while step.get("type") == "progress":
            if time.monotonic() >= end:
                raise RuntimeError("Music library setup timed out")
            time.sleep(.25)
            step = call("config/flows/get", flow_id=step["flow_id"])
        return step

    domain = "filesystem_local"
    folder = "/media/english"
    for provider in call("config/providers", provider_domain=domain):
        if not provider.get("enabled"):
            continue
        step = await_form(call("config/providers/reconfigure", instance_id=provider["instance_id"]))
        if step.get("type") != "form":
            raise RuntimeError("Cannot inspect local music library")
        try:
            values = {entry["key"]: entry.get("value") or entry.get("default_value")
                      for entry in step["entries"]}
            if values.get("path") == folder and values.get("content_type") == "music":
                return provider["instance_id"]
        finally:
            call("config/flows/abort", flow_id=step["flow_id"])

    step = await_form(call("config/providers/setup", provider_domain=domain))
    if step.get("type") != "form":
        raise RuntimeError("Local music library setup is unavailable")
    step = await_form(call("config/flows/submit", flow_id=step["flow_id"],
                           values={"path": folder, "content_type": "music"}))
    instance = (step.get("result") or {}).get("instance_id")
    if step.get("type") != "finish" or not instance:
        raise RuntimeError("Local music library setup did not finish")
    return instance
