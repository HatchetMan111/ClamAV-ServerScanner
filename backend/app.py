#!/usr/bin/env python3
"""ClamAV Scanner — FastAPI-Backend.

Web-UI, um Dateien über einen clamd-Daemon (INSTREAM-Protokoll) scannen zu
lassen. Die clamd-Backends lassen sich direkt in der UI verwalten (hinzufügen,
Standard auswählen, löschen); die gebauten React-Assets aus ../dist werden
mitserviert.
"""
import base64
import hmac
import json
import os
import socket
import struct
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# 0 = unbegrenztes Upload-Limit
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "0"))
HISTORY_MAX = int(os.environ.get("HISTORY_MAX", "50"))
SCANNER_USER = os.environ.get("SCANNER_USER", "")
SCANNER_PASS = os.environ.get("SCANNER_PASS", "")

# Seed aus Env (nur beim ersten Start, wenn noch keine Backends-Datei existiert)
SEED_HOST = os.environ.get("CLAMD_HOST", "")
SEED_PORT = int(os.environ.get("CLAMD_PORT", "3310"))

BACKENDS_FILE = Path(os.environ.get("BACKENDS_FILE", "/etc/clamav-scanner/backends.json"))
DIST_DIR = Path(__file__).resolve().parent.parent / "dist"

app = FastAPI(title="ClamAV Scanner", docs_url=None, redoc_url=None)
HISTORY: list[dict] = []
_LOCK = threading.Lock()


# ----------------------------- Backends ------------------------------------
def _load_backends() -> dict:
    if BACKENDS_FILE.is_file():
        try:
            return json.loads(BACKENDS_FILE.read_text())
        except (OSError, ValueError):
            pass
    if SEED_HOST:
        return {"default": "b1", "backends": [
            {"id": "b1", "name": "Standard", "host": SEED_HOST, "port": SEED_PORT}]}
    return {"default": None, "backends": []}


def _save_backends(data: dict) -> None:
    BACKENDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    BACKENDS_FILE.write_text(json.dumps(data, indent=2))


BACKENDS = _load_backends()


def _get_backend(bid: str | None) -> dict | None:
    for b in BACKENDS["backends"]:
        if b["id"] == bid:
            return b
    return None


def _default_backend() -> dict | None:
    return _get_backend(BACKENDS.get("default")) or (
        BACKENDS["backends"][0] if BACKENDS["backends"] else None)


# ----------------------------- Auth ----------------------------------------
@app.middleware("http")
async def basic_auth(request: Request, call_next):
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


# ----------------------------- clamd ---------------------------------------
def _simple_command(host: str, port: int, cmd: bytes) -> str:
    with socket.create_connection((host, port), timeout=15) as s:
        s.sendall(cmd + b"\x00")
        buf = b""
        while True:
            part = s.recv(1024)
            if not part:
                break
            buf += part
    return buf.decode(errors="replace").strip("\x00").strip()


def clamd_status(host: str, port: int) -> dict:
    try:
        return {"online": _simple_command(host, port, b"zPING") == "PONG",
                "version": _simple_command(host, port, b"zVERSION")}
    except OSError:
        return {"online": False, "version": ""}


def scan_stream(fp, host: str, port: int) -> dict:
    """Streamt ein dateiartiges Objekt in 1-MB-Blöcken per INSTREAM an clamd."""
    with socket.create_connection((host, port), timeout=1800) as s:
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


# ----------------------------- API -----------------------------------------
@app.get("/api/backends")
def api_backends():
    out = []
    for b in BACKENDS["backends"]:
        st = clamd_status(b["host"], b["port"])
        out.append({**b, "default": b["id"] == BACKENDS.get("default"), **st})
    return JSONResponse({"backends": out, "default": BACKENDS.get("default")})


class BackendIn(BaseModel):
    name: str = ""
    host: str
    port: int = 3310


@app.post("/api/backends")
def api_add_backend(b: BackendIn):
    bid = "b" + uuid.uuid4().hex[:8]
    entry = {"id": bid, "name": b.name or f"{b.host}:{b.port}",
             "host": b.host, "port": b.port}
    with _LOCK:
        BACKENDS["backends"].append(entry)
        if BACKENDS.get("default") is None:
            BACKENDS["default"] = bid
        _save_backends(BACKENDS)
    return JSONResponse({"ok": True, "id": bid})


@app.delete("/api/backends/{bid}")
def api_del_backend(bid: str):
    with _LOCK:
        BACKENDS["backends"] = [x for x in BACKENDS["backends"] if x["id"] != bid]
        if BACKENDS.get("default") == bid:
            BACKENDS["default"] = BACKENDS["backends"][0]["id"] if BACKENDS["backends"] else None
        _save_backends(BACKENDS)
    return JSONResponse({"ok": True})


class DefaultIn(BaseModel):
    id: str


@app.post("/api/backends/default")
def api_set_default(d: DefaultIn):
    if not _get_backend(d.id):
        return JSONResponse({"error": "Backend nicht gefunden"}, status_code=404)
    with _LOCK:
        BACKENDS["default"] = d.id
        _save_backends(BACKENDS)
    return JSONResponse({"ok": True})


@app.get("/api/status")
def api_status():
    b = _default_backend()
    return JSONResponse(clamd_status(b["host"], b["port"]) if b
                        else {"online": False, "version": ""})


@app.get("/api/history")
def api_history():
    return JSONResponse(HISTORY)


@app.post("/api/scan")
def api_scan(files: list[UploadFile] = File(...)):
    backend = _default_backend()
    if not backend:
        return JSONResponse({"error": "Kein clamd-Backend konfiguriert — bitte in der UI hinzufügen"}, status_code=400)
    if not files:
        return JSONResponse({"error": "Keine Datei empfangen"}, status_code=400)
    results = []
    for f in files:
        f.file.seek(0, os.SEEK_END)
        size = f.file.tell()
        f.file.seek(0)
        try:
            res = scan_stream(f.file, backend["host"], backend["port"])
        except OSError as exc:
            res = {"status": "error", "detail": f"clamd nicht erreichbar: {exc}"}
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


# ----------------------------- Frontend ------------------------------------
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