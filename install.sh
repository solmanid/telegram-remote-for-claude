#!/usr/bin/env bash
# Install the bot as a service: launchd on macOS, systemd on Linux, run.sh elsewhere
set -euo pipefail
cd "$(dirname "$0")"
DIR="$PWD"
OS="$(uname -s)"
die() { echo "❌ $*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || die "Run this as your normal user, not root or sudo. Claude should not have root access."
if [ "$OS" = Darwin ]; then
  case "$DIR/" in "$HOME/Desktop/"*|"$HOME/Documents/"*|"$HOME/Downloads/"*)
    die "Move the project to your home folder, such as ~/telegram-remote-for-claude. macOS limits what services can read here.";; esac
fi
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || die "uv is not installed: https://docs.astral.sh/uv/getting-started/installation/"
CLAUDE="$(command -v claude)" || die "The claude command was not found. Install Claude Code first."
"$CLAUDE" auth status >/dev/null 2>&1 || die "Sign in first: claude auth login"

uv sync --no-dev --extra voice || {
  echo "⚠️ Voice support could not be installed here; everything else will work."
  uv sync --no-dev
}
[ -f .env ] || .venv/bin/python setup.py
[ -f .env ] || exit 1
PY="$DIR/.venv/bin/python"
if "$PY" -c 'import faster_whisper' 2>/dev/null; then
  echo "Downloading the speech models (first time only, about 1.8 GB)..."
  "$PY" voice.py --download || echo "⚠️ The download failed; the first voice message will try again."
fi
SERVICE_PATH="$(dirname "$CLAUDE"):$PATH"

install_mac() {
  local label=com.claude-tg.bot plist="$HOME/Library/LaunchAgents/com.claude-tg.bot.plist"
  local logfile="$HOME/Library/Logs/claude-tg.log"
  mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
  xml() { printf '%s' "$1" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'; }
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>$(xml "$PY")</string><string>$(xml "$DIR/bot.py")</string>
  </array>
  <key>WorkingDirectory</key><string>$(xml "$DIR")</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>$(xml "$SERVICE_PATH")</string>
    <key>LANG</key><string>en_US.UTF-8</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$(xml "$logfile")</string>
  <key>StandardErrorPath</key><string>$(xml "$logfile")</string>
</dict></plist>
EOF
  plutil -lint "$plist"
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  sleep 2
  launchctl bootstrap "gui/$(id -u)" "$plist"
  echo "Logs: tail -f $logfile"
}

install_systemd() {
  local units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$units"
  esc() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s/%/%%/g'; }
  cat > "$units/claude-tg.service" <<EOF
[Unit]
Description=Claude Code Telegram bot
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$(printf '%s' "$DIR" | sed 's/%/%%/g')
Environment="PATH=$(esc "$SERVICE_PATH")"
ExecStart="$(esc "$PY")" "$(esc "$DIR/bot.py")"
Restart=always
RestartSec=10
TimeoutStopSec=30

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable claude-tg
  systemctl --user restart claude-tg
  loginctl enable-linger "$(id -un)" 2>/dev/null ||
    echo "⚠️ To start before you log in, run: sudo loginctl enable-linger $(id -un)"
  echo "Logs: journalctl --user -u claude-tg -f"
}

install_other() {
  mkdir -p "$HOME/.claude-tg"
  q() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }
  cat > run.sh <<EOF
#!/bin/sh
# Keeps the bot running without systemd or launchd
export PATH=$(q "$SERVICE_PATH")
cd $(q "$DIR") || exit 1
while :; do $(q "$PY") bot.py >> "\$HOME/.claude-tg/bot.log" 2>&1; sleep 10; done
EOF
  chmod +x run.sh
  echo "No user systemd or launchd here, so run.sh was created."
  echo "Start it:  nohup ./run.sh >/dev/null 2>&1 &"
  echo "Start at boot (crontab -e):  @reboot $DIR/run.sh"
}

if [ "$OS" = Darwin ]; then install_mac
elif command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then install_systemd
else install_other; exit 0; fi
echo "✅ Installed. Telegram should now show that this machine is online."
