#!/bin/bash
# Makes Vastok start automatically on this Mac, restart if it ever stops,
# and keep the Mac awake while it's plugged in.   Run from the vastok folder:  ./install-mac.sh
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="com.vastok.bot"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

[ -f .env ] || { echo "❌ No .env file here. Create it first (SETUP-v5.md, Part C)."; exit 1; }
[ -x .venv/bin/python ] || { echo "❌ No .venv yet. Run Part B of SETUP-v5.md first."; exit 1; }
mkdir -p logs "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-s</string>
    <string>$DIR/.venv/bin/python</string><string>$DIR/bot.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$DIR/logs/launchd.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd.log</string>
</dict>
</plist>
PL

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "✅ Vastok installed and started. It will start by itself after every restart of the Mac."
echo "   Live log:  tail -f \"$DIR/logs/vastok.log\""
echo "   Stop it:   ./stop-mac.sh"
