"""Run Wingman with a macOS launcher that declares its microphone permissions."""

import os
from pathlib import Path
import plistlib
import shutil
import site
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    if sys.platform != "darwin":
        sys.exit("Wingman microphone mode needs macOS.")
    python_bundle = Path(sys.base_prefix) / "Resources/Python.app"
    if not (python_bundle / "Contents/Info.plist").is_file():
        sys.exit("Install a framework build of Python from python.org to use this launcher.")

    # Keep the signed bundle stable across runs so macOS can remember permissions.
    launchers = (Path.home() / "Library/Application Support/Wingman/launchers"
                 / sys.version.split()[0])
    launchers.mkdir(mode=0o700, parents=True, exist_ok=True)
    launcher = launchers / "Wingman Mic.app"
    if not launcher.exists():
        with TemporaryDirectory(dir=launchers) as scratch:
            draft = Path(scratch) / launcher.name
            shutil.copytree(python_bundle, draft, symlinks=True)
            info_path = draft / "Contents/Info.plist"
            with info_path.open("rb") as handle:
                info = plistlib.load(handle)
            info.update(
                CFBundleIdentifier="com.sidd8824.wingman.mic",
                CFBundleName="Wingman Mic",
                CFBundleDisplayName="Wingman Mic",
                NSMicrophoneUsageDescription="Wingman listens when you start microphone capture.",
                NSSpeechRecognitionUsageDescription="Wingman transcribes captured speech on this Mac.",
            )
            with info_path.open("wb") as handle:
                plistlib.dump(info, handle)
            subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(draft)],
                           check=True)
            try:
                draft.rename(launcher)
            except OSError:
                # A second launch may have installed the identical bundle.
                if not launcher.is_dir():
                    raise

    with (launcher / "Contents/Info.plist").open("rb") as handle:
        executable = plistlib.load(handle)["CFBundleExecutable"]
    binary = launcher / "Contents/MacOS" / executable
    script = Path(__file__).with_name("wingman.py").resolve()
    env = os.environ.copy()
    if sys.prefix != sys.base_prefix:
        env["PYTHONPATH"] = os.pathsep.join(
            site.getsitepackages() + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
        )
    os.execve(binary, [str(binary), str(script), "--mic", *sys.argv[1:]], env)


if __name__ == "__main__":
    main()
