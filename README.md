# ClamAV Scanner

Lokale Web-UI, um beliebige Dateien über einen **bereits laufenden clamd-Daemon**
scannen zu lassen (INSTREAM-Protokoll). Kein zweiter Virenscanner, keine Cloud —
alles läuft in einem Proxmox-LXC-Container.

- **Backend:** Python / FastAPI (streamt Uploads in 1-MB-Blöcken, Basic-Auth)
- **Frontend:** React + Vite (Build liegt in `dist/`, wird vom Backend serviert)
- **Web-UI-Port:** 8780 (Bind `0.0.0.0`)

## Installation (Einzeiler auf dem Proxmox-Host)

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ClamAV-ServerScanner/main/install/clamav-scanner.sh)"
```

Der Installer erstellt selbstständig eine unprivilegierte Debian-13-LXC auf dem
Thin-Pool `local-lvm` (nächste freie CT-ID, `onboot: 1`), installiert alle
Abhängigkeiten, richtet den systemd-Service ein und startet ihn. Am Ende werden
Service-Status, HTTP-Check und die finale URL ausgegeben.

### Optionale Variablen

```bash
CTID=130 CT_HOSTNAME=scanner MEMORY=2048 DISK=8 \
CLAMD_HOST=10.120.1.138 SCANNER_USER=admin SCANNER_PASS=geheim \
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ClamAV-ServerScanner/main/install/clamav-scanner.sh)"
```

| Variable        | Standard                     | Bedeutung                          |
|-----------------|------------------------------|------------------------------------|
| `CTID`          | nächste freie ID             | Container-ID                       |
| `CT_HOSTNAME`   | clamav-scanner               | Hostname                           |
| `CORES`         | 2                            | vCPU                               |
| `MEMORY`        | 2048                         | RAM (MB)                           |
| `DISK`          | 8                            | Disk (GB, Thin-Pool)               |
| `STORAGE`       | local-lvm                    | Storage (Thin-Pool)                |
| `APP_PORT`      | 8780                         | Web-Port                           |
| `CLAMD_HOST`    | 10.120.1.138                 | clamd-Daemon                       |
| `CLAMD_PORT`    | 3310                         | clamd-Port                         |
| `SCANNER_USER`  | admin                        | Basic-Auth-Benutzer                |
| `SCANNER_PASS`  | zufällig                     | Basic-Auth-Passwort (leer = zufall)|
| `REPO_URL`      | GitHub-Repo                  | Quelle (für Tests überschreibbar)  |

## Update

```bash
ssh root@<proxmox> 'pct exec <CTID> -- bash -c "cd /opt/clamav-scanner && git pull --ff-only && systemctl restart clamav-scanner"'
```

## Deinstall

```bash
ssh root@<proxmox> 'pct stop <CTID> && pct destroy <CTID>'
```

## Große Dateien

Die App streamt ohne Komplett-Puffern. Die Obergrenze setzt **clamd**:
`StreamMaxLength` / `MaxFileSize` / `MaxScanSize` in `/etc/clamav/clamd.conf`
(Standard 25M) müssen ≥ der gewünschten Dateigröße sein, danach
`systemctl restart clamav-daemon`. Sehr große Archive brauchen RAM.

## Sicherheit

- Ohne `SCANNER_USER`/`SCANNER_PASS` ist die UI **offen** — nur im vertrauenswürdigen LAN.
- `clamd` idealerweise per `TCPAddr` (clamd.conf) oder Firewall nur für die Scanner-CT öffnen.

## Entwicklung

```bash
# Frontend bauen (dist/ wird committet)
cd frontend && npm install && npm run build
# Backend lokal (venv)
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
CLAMD_HOST=10.120.1.138 .venv/bin/uvicorn backend.app:app --port 8780
```

## Verifikation / Fehleranalyse

Der Installer prüft am Ende `systemctl is-active` + HTTP-Check und gibt bei
Fehlern die komplette Kette (Exit-Code, Zeile, Log-Auszug) aus. Für den
vollständigen Stacktrace: `bash -x install/clamav-scanner.sh`.