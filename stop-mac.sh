#!/bin/bash
# Stops Vastok and removes the auto-start. Run ./install-mac.sh to turn it back on.
LABEL="com.vastok.bot"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null && echo "⏹ Vastok stopped." || echo "Vastok wasn't running."
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
