#!/usr/bin/env bash
# Run as the operator account. Never change validator containers.
set -euo pipefail
cd "$(dirname "$0")"
root=$(pwd -P)
export FLOP_HOME="${FLOP_HOME:-$HOME/.config/flop-tg-bot}"
units="$HOME/.config/systemd/user"
umask 077
node_dir=$(dirname "$(command -v node)")
python=$(command -v python3)
for path in "$root" "$node_dir" "$python" "$FLOP_HOME"; do
  [[ "$path" =~ ^/[a-zA-Z0-9_./+-]+$ ]] || { echo "Use simple absolute paths without spaces"; exit 1; }
done
node -e 'if (parseInt(process.versions.node)<22) throw Error("Use Node.js 22 or newer")'
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
mkdir -p "$units"
for job in bot watch history; do
  case "$job" in
    bot) script=bot; options=$'Restart=on-failure\nRestartSec=10s';;
    watch) script=monitor; options=$'Type=oneshot\nTimeoutStartSec=3min';;
    history) script=history; options=$'Type=oneshot\nTimeoutStartSec=30min';;
  esac
  unit=flop-tg-$job
  cat > "$units/$unit.service" <<EOF
[Unit]
Description=FLOP Testnet Telegram $job
[Service]
WorkingDirectory=$root
Environment=PATH=$node_dir:/usr/local/bin:/usr/bin:/bin
Environment=FLOP_HOME=$FLOP_HOME
ExecStart=$python $root/$script.py
UMask=0077
NoNewPrivileges=yes
$options
EOF
  if [[ $job == bot ]]; then
    printf '[Install]\nWantedBy=default.target\n' >> "$units/$unit.service"
  else
    cat > "$units/$unit.timer" <<EOF
[Unit]
Description=FLOP Testnet $job interval
[Timer]
OnActiveSec=5s
OnUnitActiveSec=2min
AccuracySec=5s
[Install]
WantedBy=timers.target
EOF
  fi
done
if [[ ${1:-} == --units-only ]]; then exit 0; fi
python3 -c 'from config import cfg; assert cfg.is_file(), "Run python3 connect.py first"'
systemctl --user daemon-reload
systemctl --user enable --now flop-tg-{history.timer,watch.timer,bot.service}
