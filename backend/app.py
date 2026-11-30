#!/usr/bin/env python3
"""ClamAV Scanner — FastAPI-Backend.

Stellt eine Web-UI bereit, um Dateien über einen bereits laufenden clamd-Daemon
(INSTREAM-Protokoll) scannen zu lassen. Die gebauten React-Assets aus ../dist
werden mitserviert. Keine zweite Virenscanner-Instanz nötig.
"""
import base64
import hmac
import os
import socket
import struct
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

CLAMD_HOST = os.environ.get("CLAMD_HOST", "10.120.1.138")
CLAMD_PORT = int(os.environ.get("CLAMD_PORT", "3310"))
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "0"))      # 0 = unbegrenzt
HISTORY_MAX = int(os.environ.get("HISTORY_MAX", "50"))
SCANNER_USER = os.environ.get("SCANNER_USER", "")
SCANNER_PASS = os.environ.get("SCANNER_PASS", "")

DIST_DIR = Path(__file__).resolve().parent.parent / "dist"

app = FastAPI(title="ClamAV Scanner", docs_url=None, redoc_url=None)
HISTORY: list[dict] = []


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    """Basic-Auth, sofern SCANNER_USER/SCANNER_PASS gesetzt sind."""
    if SCANNER_USER or SCANNER_PASS:
        header = request.headers.get("authorization", "")
        ok = False
        if header.startswith("Basic "):
            try:
                user, _, pw = base64.b64decode(header[6:]).decode().partition(":")
                ok = hmac.compare_digest(user, SCANNER_USER) \
                    and hmac.compare_digest(pw, SCANNER_PASS)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="ClamAV Scanner"'})
    return await call_next(request)


def _simple_command(cmd: bytes) -> str:
    with socket.create_connection((CLAMD_HOST, CLAMD_PORT), timeout=15) as s:
        s.sendall(cmd + b"\x00")
        buf = b""
        while True:
            part = s.recv(1024)
            if not part:
                break
            buf += part
    return buf.decode(errors="replace").strip("\x00").strip()


def clamd_status() -> dict:
    try:
        return {"online": _simple_command(b"zPING") == "PONG",
                "version": _simple_command(b"zVERSION")}
    except OSError:
        return {"online": False, "version": ""}


def scan_stream(fp) -> dict:
    """Streamt ein dateiartiges Objekt in 1-MB-Blöcken per INSTREAM an clamd."""
    with socket.create_connection((CLAMD_HOST, CLAMD_PORT), timeout=600) as s:
        s.sendall(b"zINSTREAM\x00")
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            s.sendall(struct.pack("!I", len(chunk)) + chunk)
        s.sendall(struct.pack("!I", 0))
        buf = b""
        while True:
            part = s.recv(1024)
            if not part:
                break
            buf += part
    answer = buf.decode(errors="replace").strip("\x00").strip()
    if not answer:
        # clamd hat die Verbindung ohne Antwort geschlossen -> meist Überlastung/RAM
        return {"status": "error",
                "detail": "clamd hat nicht geantwortet (überlastet / zu wenig RAM)"}
    detail = answer[len("stream:"):].strip() if answer.startswith("stream:") else answer
    if detail == "OK":
        return {"status": "clean", "detail": "Keine Bedrohung erkannt"}
    if detail.endswith("FOUND"):
        return {"status": "infected", "detail": detail[:-len(" FOUND")].strip()}
    return {"status": "error", "detail": detail or "Unbekannter Fehler"}


def _add_history(entry: dict) -> None:
    HISTORY.insert(0, entry)
    del HISTORY[HISTORY_MAX:]


@app.get("/api/status")
def api_status():
    return JSONResponse(clamd_status())


@app.get("/api/history")
def api_history():
    return JSONResponse(HISTORY)


@app.post("/api/scan")
def api_scan(files: list[UploadFile] = File(...)):
    if not files:
        return JSONResponse({"error": "Keine Datei empfangen"}, status_code=400)
    results = []
    for f in files:
        f.file.seek(0, os.SEEK_END)
        size = f.file.tell()
        f.file.seek(0)
        try:
            res = scan_stream(f.file)
        except OSError as exc:
            res = {"status": "error", "detail": f"Daemon nicht erreichbar: {exc}"}
        entry = {
            "name": f.filename,
            "size": size,
            "status": res["status"],
            "detail": res["detail"],
            "time": datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S"),
        }
        results.append(entry)
        _add_history(entry)
    return JSONResponse({"results": results})


# --- Statische React-Assets (dist) -----------------------------------------
if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")


@app.get("/")
def index():
    index_file = DIST_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return JSONResponse({"error": "Frontend nicht gebaut (dist/index.html fehlt)"},
                        status_code=503)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("LISTEN_ADDR", "0.0.0.0"),
                port=int(os.environ.get("PORT", "8780")))