#!/bin/bash
# Restart Vastok after you change .env or update the code.
launchctl kickstart -k "gui/$(id -u)/com.vastok.bot" && echo "🔄 Vastok restarted." || echo "Not installed yet: run ./install-mac.sh"
