#!/bin/bash
# Installs (or reinstalls) the daily data update on this Mac: every day at 08:00 launchd runs
#   python src/update_data.py
# If the Mac is asleep at 08:00, it runs when the Mac wakes up.
#
# Usage (from the project folder, in Terminal):
#   bash tools/install_daily_update.sh           # install + first run now
#   bash tools/install_daily_update.sh --remove  # stop the daily update
set -e
LABEL="pt.tomascosta.fmp-update"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$1" = "--remove" ]; then
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Daily update removed."
  exit 0
fi

# The same Python you use in Terminal (Anaconda), the one that has playwright installed
PY="$(command -v python3 || command -v python)"
"$PY" -c "import playwright, pandas" 2>/dev/null || {
  echo "This Python ($PY) does not have playwright/pandas. Run: pip install -r requirements.txt"; exit 1; }

mkdir -p "$PROJECT/data/update_log" "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$PROJECT/src/update_data.py</string>
  </array>
  <key>WorkingDirectory</key><string>$PROJECT</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer></dict>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$(dirname "$PY"):/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>StandardOutPath</key><string>$PROJECT/data/update_log/launchd.log</string>
  <key>StandardErrorPath</key><string>$PROJECT/data/update_log/launchd.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Installed: every day at 08:00 with $PY"
echo "First run now (takes a few minutes the first time)..."
launchctl kickstart -k "gui/$(id -u)/$LABEL"
sleep 20
if grep -q "Operation not permitted" "$PROJECT/data/update_log/launchd.log" 2>/dev/null; then
  echo ""
  echo "macOS is blocking background access to Documents. Fix once:"
  echo "  System Settings > Privacy & Security > Full Disk Access > + > add: $PY"
  echo "  (Cmd+Shift+G to type the path), then run this script again."
else
  echo "Running in the background. Report when done: data/update_log/latest.md"
fi
