"""Install the project's dedicated, loopback-only Live Control Surface."""
from pathlib import Path
import argparse
import shutil

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--library", type=Path,
                    default=Path.home() / "Documents/Ableton/User Library")
args = parser.parse_args()
destination = args.library / "Remote Scripts/PlaygroundLive/__init__.py"
destination.parent.mkdir(parents=True, exist_ok=True)
if destination.exists():
    shutil.copy2(destination, destination.with_suffix(".py.previous"))
shutil.copy2(Path(__file__).with_name("live_remote.py"), destination)
shutil.copy2(Path(__file__).with_name('collage_runtime.py'), destination.with_name('collage_runtime.py'))
print(f"Installed: {destination}")
print("In Live Preferences > Link, Tempo & MIDI, select PlaygroundLive in an unused Control Surface row.")
