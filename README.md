# ip-widget

Windows 11 Desktop IP Widget

Run the build commands from the repository root.

## Windows build

```powershell
python -m pip install pyinstaller
python build_in_windows.py
```

The executable is written to `dist/public-ip-widget.exe`. Press Enter when prompted.

## Linux build (Raspberry Pi OS / Debian)

```bash
sudo apt update
sudo apt install python3-venv python3-tk binutils
chmod +x build_in_linux.sh
./build_in_linux.sh
```

The package is written to `out/public-ip-widget_<version>_<arch>.deb`.
