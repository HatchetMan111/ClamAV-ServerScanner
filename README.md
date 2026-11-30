# ClamAV Scanner

Lokale Web-UI, um beliebige Dateien über einen **bereits laufenden clamd-Daemon**
scannen zu lassen (INSTREAM-Protokoll). Kein zweiter Virenscanner, keine Cloud —
alles läuft in einem Proxmox-LXC-Container.

- **Backend:** Python / FastAPI (streamt Uploads in 1-MB-Blöcken, Basic-Auth)
- **Frontend:** React + Vite (Build liegt in `dist/`, wird vom Backend serviert)
- **Web-UI-Port:** 8780 (Bind `0.0.0.0`)

## Voraussetzungen (wichtig)

Diese App ist **nur die Weboberfläche** — sie enthält **keinen** Virenscanner.
Sie braucht zwingend eine **bereits laufende clamd-Instanz** (die „erste Instanz",
z. B. der ClamAV-LXC, bei uns **CT 120**), die das eigentliche Scannen übernimmt.

- **clamd erreichbar** unter `CLAMD_HOST:CLAMD_PORT` (Standard `10.120.1.138:3310`).
- clamd muss **INSTREAM** erlauben (Standard) und für große Dateien passend
  konfiguriert sein (siehe „Große Dateien").
- Prüfen auf dem clamd-Host:
  ```bash
  clamdscan --version        # clamd installiert & erreichbar
  ss -tlnp | grep 3310       # lauscht auf Port 3310
  ```

Wenn noch **kein** clamd existiert: zuerst die ClamAV-Instanz anlegen
(Proxmox-Community-Script „ClamAV"), dann diesen Scanner installieren.
Ohne erreichbaren clamd zeigt die UI „Daemon offline" und Scans schlagen fehl.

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
`systemctl restart clamav-daemon`.

**RAM beachten:** clamd braucht für große Scans viel Speicher (Archive werden
bis `MaxScanSize` expandiert). Bei zu wenig RAM wird clamd überlastet und kann
im Extremfall den ganzen Proxmox-Host blockieren. Faustregel: **RAM ≥ 2× der
größten gescannten Datei** (z. B. CT 120 mit 6–8 GB für ~1-GB-Dateien).
„Unbekannter Fehler" in der UI bedeutet: clamd hat nicht (leer) geantwortet —
meist Überlastung / zu wenig RAM.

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