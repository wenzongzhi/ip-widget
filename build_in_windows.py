# build.py
from pathlib import Path
import subprocess
import sys
from version import __version__

ROOT = Path(__file__).resolve().parent

ICON = ROOT / "ip-widget.ico"
ENTRY = ROOT / "main.pyw"
APP_NAME = "public-ip-widget"

VERSION_TEMPLATE = ROOT / "version_info.template"
VERSION_FILE = ROOT / "build" / "version_info.txt"

def version_tuple(version: str) -> tuple[int, int, int, int]:
    try:
        parts = [int(x) for x in version.split(".")]
    except ValueError:
        raise ValueError(
            f"Invalid version '{version}', expected format like '0.1.0'"
        )
    return tuple((parts + [0, 0, 0, 0])[:4])

def write_version_info():
    VERSION_FILE.parent.mkdir(exist_ok=True)

    v = version_tuple(__version__)

    text = VERSION_TEMPLATE.read_text(encoding="utf-8").format(
        filevers=v,
        prodvers=v,
        version=__version__,
    )

    VERSION_FILE.write_text(text, encoding="utf-8")

try:   
    write_version_info()
    
    subprocess.check_call([
        sys.executable, "-m", "PyInstaller",
        "--clean",
        "--version-file", str(VERSION_FILE),
        "--onefile",
        "--icon", str(ICON),
        "--name", str(APP_NAME),
        str(ENTRY),
    ], cwd=ROOT)

    
    print("\nBuild finished successfully.")

except subprocess.CalledProcessError as e:
    print(f"\nBuild failed: {e}")

except FileNotFoundError as e:
    print(f"\nFile not found: {e}")
    
input("\nPress Enter to exit...")
