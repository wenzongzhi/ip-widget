#!/usr/bin/env bash
set -euo pipefail

# Always run from the project root
cd "$(dirname "$(realpath "$0")")"

# Configuration
APP_NAME="public-ip-widget"
# VERSION="1.0.0"
# Version: single source of truth
VERSION=$(python3 -c 'from version import __version__; print(__version__)')
ENTRY="main.pyw"
ICON_FILE="ip-widget.png"

ARCH=$(dpkg --print-architecture)
PKG="build/deb-root"
DEB_FILE="out/${APP_NAME}_${VERSION}_${ARCH}.deb"
PYTHON=".venv/bin/python"

# Validate source
if [[ ! -f "$ENTRY" ]]; then
    echo "Error: Entry file not found: $ENTRY" >&2
    exit 1
fi
if [[ ! -f "$ICON_FILE" ]]; then
    echo "Error: Icon file not found: $ICON_FILE" >&2
    exit 1
fi

echo "=== Prepare Python environment ==="

if [[ ! -x "$PYTHON" ]]; then
    python3 -m venv .venv
fi

# Install PyInstaller if not already installed
if ! "$PYTHON" -m pip show pyinstaller >/dev/null 2>&1; then
    "$PYTHON" -m pip install pyinstaller
fi

# Install optional application dependencies
if [[ -f requirements.txt ]]; then
    "$PYTHON" -m pip install -r requirements.txt
fi

echo "=== Clean previous build ==="
rm -rf build dist
mkdir -p out

echo "=== Build ELF ==="

"$PYTHON" -m PyInstaller \
    --noconfirm \
    --onefile \
    --name "$APP_NAME" \
    "$ENTRY"

echo "=== Prepare Debian package ==="

install -Dm755 \
    "dist/$APP_NAME" \
    "$PKG/usr/bin/$APP_NAME"

install -Dm644 "$ICON_FILE" \
    "$PKG/usr/share/icons/hicolor/48x48/apps/$APP_NAME.png"

# Desktop launcher
install -d -m755 "$PKG/usr/share/applications"

cat > "$PKG/usr/share/applications/$APP_NAME.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$APP_NAME
Comment=Public IPv4 Monitor
Exec=/usr/bin/$APP_NAME
Icon=$APP_NAME
Terminal=false
Categories=Utility;Network;
EOF

# Package metadata
install -d -m755 "$PKG/DEBIAN"

GLIBC_MIN=$(getconf GNU_LIBC_VERSION | awk '{print $2}')

cat > "$PKG/DEBIAN/control" <<EOF
Package: $APP_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: Your Name <you@example.com>
Depends: libc6 (>= $GLIBC_MIN)
Description: Public IPv4 monitoring desktop application
EOF

chmod 644 "$PKG/DEBIAN/control"

echo "=== Build Debian package ==="

dpkg-deb --build --root-owner-group \
    "$PKG" "$DEB_FILE"

echo "=== Verify Debian package ==="

dpkg-deb --info "$DEB_FILE"
dpkg-deb --contents "$DEB_FILE"

echo "=== Build completed ==="
echo "$DEB_FILE"
