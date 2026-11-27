#!/usr/bin/env bash
# Install the free background jobs (systemd user timers):
#   jobx-status: daily inbox check at 10:00 (or at next boot if the PC was off)
#   jobx-send:   sends scheduled emails, checks every 5 minutes
#   bash scripts/install_daily.sh            install / update
#   bash scripts/install_daily.sh --remove   uninstall
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
if [[ "${1:-}" == "--remove" ]]; then
  systemctl --user disable --now jobx-status.timer jobx-send.timer 2>/dev/null || true
  rm -f "$UNIT_DIR"/jobx-status.{service,timer} "$UNIT_DIR"/jobx-send.{service,timer}
  systemctl --user daemon-reload
  echo "Removed the Jobx daily check and the scheduled-email sender."
  exit 0
fi
mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/jobx-status.service" <<UNIT
[Unit]
Description=Jobx: check inbox for replies to job applications

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=/usr/bin/python3 $ROOT/scripts/check_replies.py
UNIT
cat > "$UNIT_DIR/jobx-status.timer" <<UNIT
[Unit]
Description=Jobx: daily job application status check

[Timer]
OnCalendar=*-*-* 10:00:00
Persistent=true
RandomizedDelaySec=300

[Install]
WantedBy=timers.target
UNIT
cat > "$UNIT_DIR/jobx-send.service" <<UNIT
[Unit]
Description=Jobx: send scheduled job application emails

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=/usr/bin/python3 $ROOT/scripts/send_scheduled.py
UNIT
cat > "$UNIT_DIR/jobx-send.timer" <<UNIT
[Unit]
Description=Jobx: check for scheduled emails every 5 minutes

[Timer]
OnBootSec=2min
OnCalendar=*:0/5
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now jobx-status.timer jobx-send.timer
echo "Installed. Next runs:"
systemctl --user list-timers jobx-status.timer jobx-send.timer --no-pager | sed -n '2,3p'

echo "Logs: journalctl --user -u jobx-status.service   |   journalctl --user -u jobx-send.service"
