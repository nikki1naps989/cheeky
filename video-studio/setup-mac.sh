#!/bin/bash
# One-time setup on the Mac that runs Video Studio.
# Installs FFmpeg + Python packages, and starts the folder watcher automatically at login.
# Usage:  bash setup-mac.sh "/Users/you/Library/CloudStorage/GoogleDrive-you@domain.com/My Drive/Video Studio"
set -euo pipefail

ROOT="${1:?Pass the path to your Google Drive 'Video Studio' folder}"
HERE="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.videostudio.watch"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

command -v brew >/dev/null || { echo "Install Homebrew first: https://brew.sh"; exit 1; }
brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg
python3 -m venv "$HERE/.venv"
"$HERE/.venv/bin/pip" install -q -r "$HERE/requirements.txt"

mkdir -p "$ROOT/1 - Drop videos here"/{nikki,vital-minds,unfiltered-woman,maternal-minds} \
         "$ROOT/2 - Ready for review" "$ROOT/_processed"

# Claude sign-in for the edit planner (opens a browser once). Or put ANTHROPIC_API_KEY in ~/.zshrc.
if command -v ant >/dev/null; then ant auth status >/dev/null 2>&1 || ant auth login; fi

mkdir -p "$HOME/Library/LaunchAgents" "$HERE/logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>WorkingDirectory</key><string>$HERE</string>
  <key>ProgramArguments</key><array>
    <string>$HERE/.venv/bin/python</string><string>-m</string><string>studio</string>
    <string>watch</string><string>$ROOT</string>
  </array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HERE/logs/watch.log</string>
  <key>StandardErrorPath</key><string>$HERE/logs/watch.log</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Video Studio is watching: $ROOT/1 - Drop videos here"
echo "Log: $HERE/logs/watch.log   Stop: launchctl unload $PLIST"
