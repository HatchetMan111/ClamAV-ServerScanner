#!/usr/bin/env bash
# ClamAV Scanner — Proxmox VE Community-Scripts-konformer Installer
#
# Erzeugt eine unprivilegierte Debian-LXC (Thin-Pool local-lvm), installiert
# die Web-Scanner-UI (FastAPI-Backend + React/Vite-Frontend) und verbindet sie
# mit einem bereits laufenden clamd-Daemon (INSTREAM).
#
# Einzeiler:
#   bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ClamAV-ServerScanner/main/install/clamav-scanner.sh)"
set -euo pipefail

# ------------------- Konfiguration (Env überschreibbar) --------------------
APP_NAME="clamav-scanner"
APP_PORT="${APP_PORT:-8780}"
CTID="${CTID:-}"                          # leer = nächste freie ID
CT_HOSTNAME="${CT_HOSTNAME:-clamav-scanner}"
CORES="${CORES:-2}"
MEMORY="${MEMORY:-2048}"
DISK="${DISK:-8}"
STORAGE="${STORAGE:-local-lvm}"           # Thin-Pool, nie die Root-Platte
BRIDGE="${BRIDGE:-vmbr0}"
TEMPLATE_BASE="debian-13-standard"
REPO_URL="${REPO_URL:-https://github.com/HatchetMan111/ClamAV-ServerScanner.git}"
CLAMD_HOST="${CLAMD_HOST:-}"              # optionaler Seed; sonst in der UI hinzufuegen
CLAMD_PORT="${CLAMD_PORT:-3310}"
SCANNER_USER="${SCANNER_USER:-admin}"
SCANNER_PASS="${SCANNER_PASS:-}"

# ------------------- Logging ----------------------------------------------
RED=$'\033[1;31m'; GRN=$'\033[1;32m'; YEL=$'\033[1;33m'; NC=$'\033[0m'
LOG="/tmp/${APP_NAME}-install.log"
: > "$LOG"
msg()  { printf '%s==>%s %s\n' "$GRN" "$NC" "$*" | tee -a "$LOG"; }
warn() { printf '%s[!]%s %s\n' "$YEL" "$NC" "$*" | tee -a "$LOG"; }
err()  { printf '%s[x]%s %s\n' "$RED" "$NC" "$*" | tee -a "$LOG" >&2; }

# Zeichnet eine hübsche Box um die übergebenen Zeilen (Inhalt ASCII halten).
box() {
  local width=62 line inner pad
  printf '%s\n' "╭$(printf '─%.0s' $(seq 1 $width))╮"
  for line in "$@"; do
    inner=" $line"
    pad=$(( width - ${#inner} ))
    [ "$pad" -lt 0 ] && pad=0
    printf '│%-*s│\n' "$width" "$inner"
  done
  printf '%s\n' "╰$(printf '─%.0s' $(seq 1 $width))╯"
}

on_error() {
  local code=$? line=$1
  printf '\n%s==== INSTALLATION FEHLGESCHLAGEN ====%s\n' "$RED" "$NC"
  printf 'Exit-Code: %s   Zeile: %s\n' "$code" "$line"
  printf 'Letzte 40 Zeilen des Install-Logs (%s):\n' "$LOG"
  tail -n 40 "$LOG" 2>/dev/null || true
  printf '\nTipp: vollständigen Stacktrace mit "bash -x install/%s.sh" erhalten.\n' "$APP_NAME"
  exit "$code"
}
trap 'on_error $LINENO' ERR

# ------------------- Grundprüfungen ---------------------------------------
[ "$(id -u)" -eq 0 ] || { err "Bitte als root ausführen."; exit 1; }
command -v pct >/dev/null || { err "Kein Proxmox-Host (pct fehlt)."; exit 1; }
# ------------------- CT-ID & Existenz -------------------------------------
if [ -z "$CTID" ]; then CTID="$(pvesh get /cluster/nextid)"; fi
CT_EXISTS=0
if pct status "$CTID" >/dev/null 2>&1; then CT_EXISTS=1; fi

# ------------------- Passwort (idempotent) --------------------------------
if [ -z "$SCANNER_PASS" ] && [ "$CT_EXISTS" -eq 1 ]; then
  SCANNER_PASS="$(pct exec "$CTID" -- sh -c \
    "sed -n 's/^Environment=SCANNER_PASS=//p' /etc/systemd/system/clamav-scanner.service" 2>/dev/null || true)"
fi
if [ -z "$SCANNER_PASS" ]; then
  if command -v openssl >/dev/null; then
    SCANNER_PASS="$(openssl rand -hex 9)"
  else
    SCANNER_PASS="$(cat /proc/sys/kernel/random/uuid | tr -d '-')"
  fi
  warn "Zufälliges Passwort erzeugt: $SCANNER_PASS"
fi

# ------------------- Container erstellen (idempotent) ---------------------
if [ "$CT_EXISTS" -eq 1 ]; then
  warn "CT $CTID existiert bereits — überspringe Erstellung, aktualisiere nur die App."
else
  TFILE="$(pveam list local 2>/dev/null | grep -oE "${TEMPLATE_BASE}[^ ]*\.tar\.(zst|xz|gz)" | sort -V | tail -1 || true)"
  if [ -z "$TFILE" ]; then
    msg "Lade Template $TEMPLATE_BASE herunter …"
    pveam update >/dev/null
    TFILE="$(pveam available --section system | grep -oE "${TEMPLATE_BASE}[^ ]*\.tar\.(zst|xz|gz)" | sort -V | tail -1)"
    [ -n "$TFILE" ] || { err "Template $TEMPLATE_BASE nicht verfügbar."; exit 1; }
    pveam download local "$TFILE" >/dev/null
  fi
  msg "Erstelle Container $CTID ($CT_HOSTNAME) auf $STORAGE:$DISK GB …"
  pct create "$CTID" "local:vztmpl/$TFILE" \
    --hostname "$CT_HOSTNAME" \
    --rootfs "${STORAGE}:${DISK}" \
    --cores "$CORES" --memory "$MEMORY" \
    --net0 "name=eth0,bridge=${BRIDGE},ip=dhcp" \
    --nameserver "1.1.1.1 9.9.9.9" \
    --unprivileged 1 --features nesting=0 \
    --onboot 1 \
    --description "ClamAV Scanner (Web-UI fuer einen clamd-Daemon)" >> "$LOG" 2>&1
fi

# ------------------- Start + Netz -----------------------------------------
pct status "$CTID" 2>/dev/null | grep -q running || pct start "$CTID" 2>&1 | tee -a "$LOG"
msg "Warte auf Netzwerk im Container …"
for _ in $(seq 1 40); do
  pct exec "$CTID" -- sh -c 'ip -4 addr show eth0 | grep -q "inet "' 2>/dev/null && break
  sleep 1
done
# ------------------- In-Container-Setup -----------------------------------
TMP="$(mktemp -d)"
cat > "$TMP/setup.sh" <<SETUP
#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
APP_DIR=/opt/clamav-scanner
mkdir -p /etc/clamav-scanner
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3-venv python3-pip git ca-certificates curl
if [ -d "\$APP_DIR/.git" ]; then
  git -C "\$APP_DIR" pull --ff-only
else
  git clone "${REPO_URL}" "\$APP_DIR"
fi
python3 -m venv "\$APP_DIR/.venv"
"\$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"\$APP_DIR/.venv/bin/pip" install -q -r "\$APP_DIR/backend/requirements.txt"
cat > /etc/systemd/system/clamav-scanner.service <<'UNIT'
[Unit]
Description=ClamAV Scanner (Web-UI fuer clamd)
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
WorkingDirectory=/opt/clamav-scanner
Environment=CLAMD_HOST=__CLAMD_HOST__
Environment=CLAMD_PORT=__CLAMD_PORT__
Environment=PORT=__APP_PORT__
Environment=LISTEN_ADDR=0.0.0.0
Environment=SCANNER_USER=__SCANNER_USER__
Environment=SCANNER_PASS=__SCANNER_PASS__
ExecStart=/opt/clamav-scanner/.venv/bin/uvicorn backend.app:app --host 0.0.0.0 --port __APP_PORT__
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT
sed -i "s#__CLAMD_HOST__#${CLAMD_HOST}#g; s#__CLAMD_PORT__#${CLAMD_PORT}#g; s#__APP_PORT__#${APP_PORT}#g; s#__SCANNER_USER__#${SCANNER_USER}#g; s#__SCANNER_PASS__#${SCANNER_PASS}#g" /etc/systemd/system/clamav-scanner.service
systemctl daemon-reload
systemctl enable clamav-scanner >/dev/null 2>&1 || true
systemctl restart clamav-scanner
SETUP
msg "Installiere App im Container (apt, venv, pip, systemd) …"
pct push "$CTID" "$TMP/setup.sh" /root/setup.sh >> "$LOG" 2>&1
pct exec "$CTID" -- bash /root/setup.sh >> "$LOG" 2>&1
rm -rf "$TMP"
# ------------------- Verifikation -----------------------------------------
msg "Verifikation (Service + HTTP) …"
ACTIVE="$(pct exec "$CTID" -- systemctl is-active clamav-scanner 2>/dev/null || true)"
IP="$(pct exec "$CTID" -- sh -c "ip -4 addr show eth0 | awk '/inet /{print \$2}' | cut -d/ -f1" 2>/dev/null || true)"
HTTP="$(pct exec "$CTID" -- sh -c "curl -s -o /dev/null -w '%{http_code}' http://localhost:${APP_PORT}/" 2>/dev/null || echo 000)"
BACKEND_JSON="$(pct exec "$CTID" -- sh -c "curl -s -u '${SCANNER_USER}:${SCANNER_PASS}' http://localhost:${APP_PORT}/api/status" 2>/dev/null || true)"
if printf '%s' "$BACKEND_JSON" | grep -q '"online":true'; then BACKEND_STATE="online"; else BACKEND_STATE="offline"; fi

if [ "$ACTIVE" = "active" ] && { [ "$HTTP" = "200" ] || [ "$HTTP" = "401" ]; }; then
  URL="http://${IP}:${APP_PORT}"
  if [ -n "$CLAMD_HOST" ]; then
    BACKEND_LINE="Backend    : clamd ${CLAMD_HOST}:${CLAMD_PORT}  [${BACKEND_STATE}]"
  else
    BACKEND_LINE="Backend    : in der UI hinzufuegen (Button 'Backends')"
  fi
  printf '\n'
  box \
    "ClamAV Scanner ist bereit!" \
    "" \
    "Web-UI     : ${URL}" \
    "Login      : ${SCANNER_USER} / ${SCANNER_PASS}" \
    "Container  : CT ${CTID} (${CT_HOSTNAME})  -  ${IP}" \
    "${BACKEND_LINE}" \
    "" \
    "Details    : ${LOG}"
  printf '  %sFertig.%s Viel Spass mit deinem Virenscanner.\n\n' "$GRN" "$NC"
  printf 'SUCCESS: %s | %s/%s | CT %s\n' \
    "$URL" "$SCANNER_USER" "$SCANNER_PASS" "$CTID" >> "$LOG"
else
  err "Verifikation fehlgeschlagen (Service='$ACTIVE', HTTP='$HTTP'). Vollständiges Log: ${LOG}"
  exit 1
fi