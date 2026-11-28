#!/bin/sh
# Serviço launchd da Mila (macOS).
# Uso: ./scripts/service.sh {install|start|stop|restart|status|logs|backup|uninstall}
set -eu

LABEL="com.local.mila"
BACKUP_LABEL="$LABEL.backup"
DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
BACKUP_PLIST="$HOME/Library/LaunchAgents/$BACKUP_LABEL.plist"
LOG_DIR="$DIR/data/logs"
BACKUP_DIR="$DIR/data/backups"
PY="$(command -v python3)"
DOMAIN="gui/$(id -u)"
PORT="$(grep -E '^PORT=' "$DIR/.env" 2>/dev/null | cut -d= -f2 || true)"
PORT="${PORT:-8790}"

loaded() { launchctl print "$DOMAIN/$1" >/dev/null 2>&1; }

write_plist() {
  mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$DIR/app.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>StandardOutPath</key><string>$LOG_DIR/out.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/err.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
    <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
}

write_backup_plist() {
  mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR" "$BACKUP_DIR"
  cat > "$BACKUP_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$BACKUP_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$DIR/scripts/backup.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>3</integer>
    <key>Minute</key><integer>15</integer>
  </dict>
  <key>StandardOutPath</key><string>$LOG_DIR/backup.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/backup.err.log</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
    <key>BACKUP_KEEP</key><string>14</string>
    <key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
}

load_job() {  # $1 = label, $2 = plist
  launchctl enable "$DOMAIN/$1" 2>/dev/null || true
  launchctl bootout "$DOMAIN/$1" 2>/dev/null || true
  sleep 1
  launchctl bootstrap "$DOMAIN" "$2"
}

do_install() {
  write_plist
  write_backup_plist
  load_job "$LABEL" "$PLIST"
  launchctl kickstart -k "$DOMAIN/$LABEL"
  load_job "$BACKUP_LABEL" "$BACKUP_PLIST"
  sleep 1
  do_status
}

do_start() {
  [ -f "$PLIST" ] || write_plist
  [ -f "$BACKUP_PLIST" ] || write_backup_plist
  load_job "$LABEL" "$PLIST"
  launchctl kickstart -k "$DOMAIN/$LABEL"
  load_job "$BACKUP_LABEL" "$BACKUP_PLIST"
  sleep 1
  do_status
}

do_stop() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl disable "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootout "$DOMAIN/$BACKUP_LABEL" 2>/dev/null || true
  launchctl disable "$DOMAIN/$BACKUP_LABEL" 2>/dev/null || true
  echo "parado (não volta no próximo login; use start para religar)"
}

do_status() {
  if loaded "$LABEL"; then
    echo "launchd: carregado ($LABEL)"
    launchctl print "$DOMAIN/$LABEL" 2>/dev/null | grep -E \
      'state =|pid =|last exit code|program =' | sed 's/^[[:space:]]*/  /'
  else
    echo "launchd: parado"
  fi
  printf "  health: "
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    echo "ok (http://127.0.0.1:$PORT)"
  else
    echo "sem resposta na porta $PORT"
  fi
  if loaded "$BACKUP_LABEL"; then
    echo "  backup: agendado (03:15, retenção 14)"
  else
    echo "  backup: não agendado"
  fi
  LAST="$(ls -t "$BACKUP_DIR"/mila-*.db 2>/dev/null | head -1 || true)"
  if [ -n "$LAST" ]; then
    echo "  último backup: $(basename "$LAST")"
  fi
  echo "  logs:   $LOG_DIR/out.log"
}

do_logs() {
  for f in "$LOG_DIR/out.log" "$LOG_DIR/err.log" "$LOG_DIR/backup.log" "$LOG_DIR/backup.err.log"; do
    [ -f "$f" ] || continue
    echo "== $f"
    if [ "${2:-}" = "-f" ]; then tail -f "$f"; else tail -n 40 "$f"; fi
  done
}

do_backup() {
  mkdir -p "$BACKUP_DIR"
  "$PY" "$DIR/scripts/backup.py"
}

do_uninstall() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl disable "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootout "$DOMAIN/$BACKUP_LABEL" 2>/dev/null || true
  launchctl disable "$DOMAIN/$BACKUP_LABEL" 2>/dev/null || true
  rm -f "$PLIST" "$BACKUP_PLIST"
  echo "serviço removido (dados e backups em $DIR/data preservados)"
}

case "${1:-}" in
  install)   do_install ;;
  start)     do_start ;;
  stop)      do_stop ;;
  restart)   do_stop; do_start ;;
  status)    do_status ;;
  logs)      do_logs "$@" ;;
  backup)    do_backup ;;
  uninstall) do_uninstall ;;
  *)
    echo "uso: $0 {install|start|stop|restart|status|logs [-f]|backup|uninstall}"
    exit 1
    ;;
esac
