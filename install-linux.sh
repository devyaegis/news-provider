#!/usr/bin/env bash
# Run News Provider in the background on Linux, starting at login (systemd user service).
#   ./install-linux.sh          only this computer: http://localhost:8790
#   ./install-linux.sh --lan    your team on the same network can open it too
#   ./install-linux.sh --remove
set -e
cd "$(dirname "$0")"
UNIT="$HOME/.config/systemd/user/news-provider.service"

if [ "${1:-}" = "--remove" ]; then
  systemctl --user disable --now news-provider.service 2>/dev/null || true
  rm -f "$UNIT"; systemctl --user daemon-reload
  echo "Removed."; exit 0
fi

LAN=""; [ "${1:-}" = "--lan" ] && LAN=" --lan"
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<EOF
[Unit]
Description=News Provider daily digest
After=network-online.target

[Service]
ExecStart=$(command -v python3) $PWD/serve.py$LAN
Restart=on-failure

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now news-provider.service
echo "Running: http://localhost:8790"
[ -n "$LAN" ] && echo "Your team: http://$(hostname):8790 (allow port 8790 in your firewall if they can't reach it)"
echo "Logs: journalctl --user -u news-provider -f"
