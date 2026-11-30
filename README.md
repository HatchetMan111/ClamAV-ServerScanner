# ClamAV Scanner

Eine lokale **Web-Oberfläche**, um Dateien mit einem Virenscanner (clamd) zu
prüfen. Du legst Dateien per Drag & Drop in die Oberfläche und siehst sofort,
ob sie sauber oder infiziert sind.

- **Backend:** Python (FastAPI) — streamt große Dateien, ohne sie komplett zu laden
- **Frontend:** React + Vite (moderne, responsive Oberfläche)
- **Web-UI-Port:** 8780 (erreichbar unter `http://<container-ip>:8780`)
- **Lokal & ohne Cloud:** alles läuft in einem Proxmox-LXC-Container

## Voraussetzung: ein laufender clamd

Diese Anwendung ist **nur die Oberfläche** — den eigentlichen Virenscanner
(den **clamd-Daemon**) bringt sie **nicht** mit. Du brauchst also eine bereits
laufende clamd-Instanz, die im Netz erreichbar ist. Wenn du noch keine hast,
richte zuerst eine ein (z. B. über das Proxmox-Community-Script „ClamAV").

Nach der Installation fügst du diesen clamd **direkt in der Oberfläche** hinzu
(Button „Backends" → Host/IP + Port → Hinzufügen). Mehrere Backends sind möglich;
das als „Standard" markierte wird zum Scannen verwendet.

## Installation (Einzeiler auf dem Proxmox-Host)

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ClamAV-ServerScanner/main/install/clamav-scanner.sh)"
```

Der Installer erstellt selbstständig einen unprivilegierten Debian-13-Container
auf dem Thin-Pool `local-lvm` (nächste freie Container-ID, `onboot: 1`),
installiert alle Abhängigkeiten, richtet den systemd-Service ein und startet ihn.
Am Ende siehst du die finale Adresse und den Login.

### Optionale Variablen

```bash
CTID=130 CT_HOSTNAME=scanner MEMORY=2048 DISK=8 \
SCANNER_USER=admin SCANNER_PASS=geheim \
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ClamAV-ServerScanner/main/install/clamav-scanner.sh)"
```

| Variable        | Standard          | Bedeutung                                   |
|-----------------|-------------------|---------------------------------------------|
| `CTID`          | nächste freie ID  | Container-ID                                |
| `CT_HOSTNAME`   | clamav-scanner    | Hostname des Containers                     |
| `CORES`         | 2                 | vCPU                                        |
| `MEMORY`        | 2048              | RAM (MB)                                    |
| `DISK`          | 8                 | Disk (GB, Thin-Pool)                        |
| `STORAGE`       | local-lvm         | Storage (Thin-Pool)                         |
| `APP_PORT`      | 8780              | Web-Port                                    |
| `SCANNER_USER`  | admin             | Benutzer für den Login                      |
| `SCANNER_PASS`  | zufällig          | Passwort (leer = zufällig generiert)        |
| `CLAMD_HOST`    | (leer)            | optionaler Start-Backend (sonst per UI)     |
| `CLAMD_PORT`    | 3310              | Port des Start-Backends                     |
| `REPO_URL`      | GitHub-Repo       | Quelle (für eigene Tests überschreibbar)    |

## Erste Schritte

1. Im Browser `http://<container-ip>:8780` öffnen und mit dem Login anmelden.
2. Oben auf **„Backends"** klicken.
3. Host/IP und Port des laufenden clamd eintragen → **Hinzufügen**.
4. Das gewünschte Backend als **Standard** markieren.
5. Dateien per Drag & Drop ablegen — das Ergebnis erscheint sofort.

## Update

```bash
ssh root@<proxmox-host> 'pct exec <CTID> -- bash -c "cd /opt/clamav-scanner && git pull --ff-only && systemctl restart clamav-scanner"'
```

## Deinstall

```bash
ssh root@<proxmox-host> 'pct stop <CTID> && pct destroy <CTID>'
```

## Große Dateien

Die Oberfläche lädt Dateien stückweise und puffert sie nicht komplett im RAM.
Die eigentliche Obergrenze setzt der **clamd**:

- In `/etc/clamav/clamd.conf` müssen `StreamMaxLength`, `MaxFileSize` und
  `MaxScanSize` mindestens so groß wie die gewünschte Datei sein
  (Standard ist oft nur 25M), danach `systemctl restart clamav-daemon`.
- **RAM einplanen:** clamd braucht für große Scans viel Speicher (Archive werden
  bis `MaxScanSize` entpackt). Faustregel: **RAM ≥ 2× der größten Datei**.
  Zu wenig RAM führt dazu, dass clamd überlastet wird und im Extremfall den
  ganzen Host blockiert.
- Erscheint in der Oberfläche „clamd hat nicht geantwortet", ist der Daemon
  meist überlastet oder hat zu wenig RAM.

## Sicherheit

- Der Login schützt die Oberfläche. Ohne `SCANNER_USER`/`SCANNER_PASS` ist sie
  **offen** — nur im vertrauenswürdigen Netz betreiben.
- clamd selbst sollte nur für den Scanner-Container erreichbar sein
  (z. B. per `TCPAddr` in der `clamd.conf` oder per Firewall).

## Entwicklung

```bash
# Oberfläche bauen (der Build in dist/ wird mitcommittet)
cd frontend && npm install && npm run build

# Backend lokal starten (Backend in der UI oder per Env hinzufügen)
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
BACKENDS_FILE=/tmp/backends.json .venv/bin/uvicorn backend.app:app --port 8780
```

## Fehleranalyse

Der Installer prüft am Ende, ob der Service läuft und die Oberfläche antwortet,
und gibt bei Fehlern die komplette Kette aus (Exit-Code, Zeile, Log-Auszug).
Für den vollständigen Ablauf: `bash -x install/clamav-scanner.sh`.