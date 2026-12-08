"""Read compressed layer sizes for the Windows installer's Linux images at build time."""
import hashlib
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def layer_catalog(repository, reference):
    query = urlencode({"service": "ghcr.io", "scope": f"repository:{repository}:pull"})
    with urlopen("https://ghcr.io/token?" + query, timeout=30) as response:
        token = json.load(response)["token"]
    headers = {"Authorization": "Bearer " + token, "Accept": ", ".join((
        "application/vnd.oci.image.index.v1+json", "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json"))}

    def manifest(ref):
        url = f"https://ghcr.io/v2/{repository}/manifests/{ref}"
        with urlopen(Request(url, headers=headers), timeout=30) as response:
            raw = response.read()
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        if ref.startswith("sha256:") and ref != digest:
            raise ValueError("Image manifest digest mismatch")
        return json.loads(raw), digest

    index, digest = manifest(reference)
    by_platform = {}
    for entry in index["manifests"]:
        platform = entry["platform"]
        if platform["os"] == "linux" and platform["architecture"] in ("amd64", "arm64"):
            layers = manifest(entry["digest"])[0]["layers"]
            by_platform[platform["architecture"]] = {layer["digest"][7:19]: layer["size"] for layer in layers}
    if set(by_platform) != {"amd64", "arm64"}:
        raise ValueError("Expected Linux amd64 and arm64 images")
    return digest, by_platform


def release_sizes(app_digest, template):
    ref = re.search(r"^    image: ghcr.io/(music-assistant/server):([\w.-]+)$", template, re.M)
    if not ref:
        raise ValueError("Cannot identify the managed Music Assistant image")
    app = layer_catalog("wooo-li/cuckoocue", app_digest)[1]
    music_digest, music = layer_catalog(*ref.groups())
    return {"app": app, "music": music}, ref.group(0).strip()[7:], music_digest
