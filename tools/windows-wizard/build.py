"""Build the per-user Windows EXE with a .NET Framework compiler (Roslyn csc).

Pass the amd64/arm64 index digest verified by the image release workflow.
The EXE embeds the shared wizard and the version-pinned Compose definition.
"""
import argparse
import json

from image_sizes import release_sizes
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from listening import __version__


def build(out, digest, compiler, framework_refs=None, with_image_sizes=False, worker=None):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("A verified GHCR multi-platform digest is required")
    image = "ghcr.io/wooo-li/cuckoocue:" + __version__
    template = (HERE / "compose.yaml").read_text(encoding="utf-8")
    if template.count("image: " + image + "\n") != 1:
        raise ValueError("Windows installer image must match the application version")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        template = template.replace(image, image + "@" + digest)
        music_base = (ROOT / "listening/Music-Assistant.compose.yaml").read_text(encoding="utf-8")
        catalog = {}
        if with_image_sizes:
            catalog, music_image, music_digest = release_sizes(digest, template)
            template = template.replace(music_image + "\n", music_image + "@" + music_digest + "\n")
            music_base = music_base.replace(music_image + "\n", music_image + "@" + music_digest + "\n")
        (temp / "compose.yaml").write_text(template.replace("image: " + image + "@" + digest,
                                                       "image: ${EL_IMAGE:-" + image + "@" + digest + "}"))
        (temp / "music-base.yaml").write_text(music_base)
        (temp / "image-sizes.json").write_text(json.dumps(catalog))
        (temp / "version.txt").write_text(__version__)
        (temp / "NOTICE.txt").write_text("\n\n".join((ROOT / f).read_text(encoding="utf-8") for f in
                                                ("NOTICE","LICENSE","LICENSING.md","COPYING","THIRD_PARTY_NOTICES.md")), encoding="utf-8")
        png = (ROOT / "listening/static/icons/icon-192.png").read_bytes()
        icon = temp / "app.ico"
        icon.write_bytes(struct.pack("<HHH",0,1,1) + struct.pack("<BBBBHHII",192,192,0,0,1,32,len(png),22) + png)
        resources = {"compose.yaml":temp/"compose.yaml","version.txt":temp/"version.txt",
                     "NOTICE.txt":temp/"NOTICE.txt","wizard.py":ROOT/"listening/first_run.py",
                     "image-sizes.json":temp/"image-sizes.json","music-base.yaml":temp/"music-base.yaml","discover.ps1":HERE/"discover.ps1"}
        if worker is None:
            if sys.platform != "win32":
                raise ValueError("Supply a Windows --worker built from compose_update_worker.py")
            subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--noconsole", "--clean",
                            "--paths", str(ROOT), "--name", "CuckooCueUpdate", "--distpath", str(temp), "--workpath", str(temp/"work"),
                            "--specpath", str(temp), "--add-data", str(ROOT/"tools/pre_upgrade.py") + ";.",
                            str(ROOT/"tools/compose_update_worker.py")], check=True)
            worker = temp / "CuckooCueUpdate.exe"
        resources["CuckooCueUpdate.exe"] = worker
        info = temp / "AssemblyInfo.cs"
        info.write_text('using System.Reflection;\n[assembly: AssemblyProduct("CuckooCue")]\n'
                        '[assembly: AssemblyTitle("CuckooCue Setup")]\n'
                        f'[assembly: AssemblyVersion("{__version__}.0")]\n'
                        f'[assembly: AssemblyFileVersion("{__version__}.0")]\n')
        target = out / f"CuckooCue-Setup-{__version__}-Windows-preview.exe"
        references = ["System.Windows.Forms", "System.Drawing", "Microsoft.CSharp", "System.Web.Extensions"]
        compiler_flags = []
        if framework_refs is not None:
            # Cross-build against the Windows API surface, not Mono runtime extensions.
            compiler_flags = ["-noconfig", "-nostdlib+"]
            references += ["mscorlib", "System", "System.Core"]
        elif sys.platform != "win32":
            raise ValueError("Cross-builds require --framework-refs pointing to .NET Framework 4.8 reference assemblies")
        ref_dir = framework_refs or Path()
        subprocess.run([compiler,*compiler_flags,"-nologo","-codepage:65001","-target:winexe","-platform:anycpu","-optimize+",
                        "-deterministic","-win32manifest:"+str(HERE/"app.manifest"),"-win32icon:"+str(icon),"-out:"+str(target),
                        *["-r:"+str(ref_dir/(name+".dll")) for name in references],
                        *["-resource:"+str(p)+","+name for name,p in resources.items()],str(info),str(HERE/"DownloadProgress.cs"),str(HERE/"Setup.cs")],check=True)
        return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--with-image-sizes", action="store_true", help="Embed verified compressed sizes for release images")
    parser.add_argument("--compiler", default=shutil.which("csc") or "csc")
    parser.add_argument("--framework-refs", type=Path, help=".NET Framework 4.8 reference assembly directory (required for cross-builds)")
    parser.add_argument("--worker", type=Path, help="Prebuilt Windows update worker for cross builds")
    args=parser.parse_args()
    print(build(args.out, args.digest, args.compiler, args.framework_refs, args.with_image_sizes, args.worker))
