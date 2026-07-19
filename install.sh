#!/usr/bin/env bash
# Register Plimsoll in the KDE application menu (per-user, no sudo).
set -euo pipefail

APP_DIR="$(dirname "$(readlink -f "$0")")"
DESKTOP_DIR="$HOME/.local/share/applications"
DESKTOP_FILE="$DESKTOP_DIR/plimsoll.desktop"

chmod +x "$APP_DIR/bin/plimsoll"
mkdir -p "$DESKTOP_DIR"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Plimsoll
GenericName=Claude Code Usage
Comment=Token usage and limit gauges for Claude Code
Exec=$APP_DIR/bin/plimsoll
Icon=utilities-system-monitor
Terminal=false
Categories=Utility;Development;
StartupNotify=true
EOF

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true

# Remove the entry from before the project was renamed, if present.
rm -f "$DESKTOP_DIR/claude-usage.desktop"

echo "Installed: $DESKTOP_FILE"
echo "Search for 'Plimsoll' in your application launcher."
