import { useCallback, useEffect, useRef, useState } from "react";

const ICONS = {
  clean: (
    <svg className="ico" viewBox="0 0 24 24" fill="#a3e635">
      <path d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5l-8-3zm-1 13.5-3-3 1.4-1.4L11 12.7l4.6-4.6L17 9.5z" />
    </svg>
  ),
  infected: (
    <svg className="ico" viewBox="0 0 24 24" fill="#f87171">
      <path d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5l-8-3zm1 14h-2v-2h2zm0-3h-2V8h2z" />
    </svg>
  ),
  error: (
    <svg className="ico" viewBox="0 0 24 24" fill="#fbbf24">
      <path d="M12 2 1 21h22L12 2zm1 15h-2v-2h2zm0-3h-2V9h2z" />
    </svg>
  ),
};
const LABELS = { clean: "sauber", infected: "infiziert", error: "Fehler" };

function fmtSize(b) {
  if (b < 1024) return b + " B";
  if (b < 1048576) return (b / 1024).toFixed(1) + " KB";
  if (b < 1073741824) return (b / 1048576).toFixed(1) + " MB";
  return (b / 1073741824).toFixed(2) + " GB";
}

export default function App() {
  const [backends, setBackends] = useState([]);
  const [defaultId, setDefaultId] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [drag, setDrag] = useState(false);
  const [results, setResults] = useState([]);
  const [history, setHistory] = useState([]);
  const [showMgr, setShowMgr] = useState(false);
  const [form, setForm] = useState({ name: "", host: "", port: "3310" });
  const inputRef = useRef(null);

  const loadBackends = useCallback(async () => {
    try {
      const r = await fetch("/api/backends");
      const d = await r.json();
      setBackends(d.backends || []);
      setDefaultId(d.default);
    } catch {
      setBackends([]);
    }
  }, []);

  useEffect(() => {
    loadBackends();
    fetch("/api/history").then((r) => r.json()).then(setHistory).catch(() => {});
    const t = setInterval(loadBackends, 15000);
    return () => clearInterval(t);
  }, [loadBackends]);

  const addBackend = async (e) => {
    e.preventDefault();
    await fetch("/api/backends", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: form.name, host: form.host, port: Number(form.port) }),
    });
    setForm({ name: "", host: "", port: "3310" });
    loadBackends();
  };

  const deleteBackend = async (id) => {
    await fetch(`/api/backends/${id}`, { method: "DELETE" });
    loadBackends();
  };

  const setDefault = async (id) => {
    await fetch("/api/backends/default", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
    loadBackends();
  };

  const scanFiles = async (files) => {
    if (!files || !files.length) return;
    setScanning(true);
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    try {
      const r = await fetch("/api/scan", { method: "POST", body: fd });
      const data = await r.json();
      if (data.results) {
        setResults((prev) => [...data.results].reverse().concat(prev));
        setHistory((prev) => data.results.slice().reverse().concat(prev).slice(0, 50));
      } else if (data.error) {
        alert("Fehler: " + data.error);
      }
    } catch (e) {
      alert("Scan fehlgeschlagen: " + e);
    } finally {
      setScanning(false);
      loadBackends();
    }
  };

  const onDrop = (e) => {
    e.preventDefault();
    setDrag(false);
    scanFiles(e.dataTransfer.files);
  };

  const def = backends.find((b) => b.id === defaultId) || null;
  const online = !!def?.online;
  const counts = results.reduce(
    (a, r) => ((a[r.status] = (a[r.status] || 0) + 1), a),
    { clean: 0, infected: 0, error: 0 }
  );

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true">
            <path fill="currentColor" d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5l-8-3zm0 2.2 6 2.2V11c0 3.9-2.4 7.3-6 8.8-3.6-1.5-6-4.9-6-8.8V6.4l6-2.2z" />
            <path fill="currentColor" d="m10.5 14.5-2-2L7 14l3.5 3.5L17 11l-1.5-1.5z" />
          </svg>
          <div>
            <h1>ClamAV Scanner</h1>
            <p className="sub">lokaler Virenscan · clamd-Backend</p>
          </div>
        </div>
        <div className="top-actions">
          <div className="status" data-online={online}>
            <span className="dot"></span>
            <span>{def ? (online ? "online" : "offline") + " · " + def.host + ":" + def.port : "kein Backend"}</span>
          </div>
          <button className="btn" onClick={() => setShowMgr(true)}>Backends</button>
        </div>
      </header>

      <main>
        <section
          className={"drop" + (drag ? " drag" : "") + (!def ? " disabled" : "")}
          onDragEnter={(e) => { e.preventDefault(); setDrag(true); }}
          onDragOver={(e) => e.preventDefault()}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          onClick={() => def && inputRef.current.click()}
        >
          <div className="drop-inner">
            <svg viewBox="0 0 24 24" width="40" height="40" aria-hidden="true">
              <path fill="currentColor" d="M12 3a5 5 0 0 0-4.9 4H6a4 4 0 0 0-.6 8A5.5 5.5 0 0 0 11 19h1v-6l-2 2-1.4-1.4L12 9.2l3.4 4.4L14 15l-2-2v6h1a5.5 5.5 0 0 0 5.6-4A4 4 0 0 0 18 7h-1.1A5 5 0 0 0 12 3z" />
            </svg>
            {!def ? (
              <>
                <p className="drop-title">Noch kein clamd-Backend</p>
                <p className="drop-hint">Bitte zuerst einen clamd-Daemon hinzufügen · <span className="link" onClick={(e) => { e.stopPropagation(); setShowMgr(true); }}>Backends verwalten</span></p>
              </>
            ) : (
              <>
                <p className="drop-title">{scanning ? "scanne …" : "Dateien hier ablegen"}</p>
                <p className="drop-hint">oder <span className="link">auswählen</span> · mehrere möglich · große Dateien willkommen</p>
              </>
            )}
            <input ref={inputRef} type="file" multiple hidden
              onChange={(e) => { scanFiles(e.target.files); e.target.value = ""; }} />
          </div>
        </section>

        {results.length > 0 && (
          <section className="summary">
            <div className="sum-card clean"><span>{counts.clean}</span><label>sauber</label></div>
            <div className="sum-card infected"><span>{counts.infected}</span><label>infiziert</label></div>
            <div className="sum-card error"><span>{counts.error}</span><label>Fehler</label></div>
          </section>
        )}

        <section className="results">
          {results.map((r, i) => (
            <div className={"result " + r.status} key={i}>
              {ICONS[r.status]}
              <div>
                <div className="name">{r.name}</div>
                <div className="meta">{r.detail} · {fmtSize(r.size)} · {r.time}</div>
              </div>
              <div className="badge">{LABELS[r.status]}</div>
            </div>
          ))}
        </section>

        <section className="history">
          <h2>Letzte Scans</h2>
          {history.length === 0 ? (
            <p className="empty">Noch keine Scans in dieser Sitzung.</p>
          ) : (
            <table id="history-table">
              <thead><tr><th>Zeit</th><th>Datei</th><th>Größe</th><th>Status</th><th>Detail</th></tr></thead>
              <tbody>
                {history.map((r, i) => (
                  <tr key={i}>
                    <td>{r.time}</td><td>{r.name}</td><td>{fmtSize(r.size)}</td>
                    <td><span className={"pill " + r.status}>{LABELS[r.status]}</span></td>
                    <td className="detail">{r.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>

      {showMgr && (
        <div className="overlay" onClick={() => setShowMgr(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h2>clamd-Backends</h2>
              <button className="close" onClick={() => setShowMgr(false)}>✕</button>
            </div>
            <p className="modal-sub">Der Scanner nutzt das als Standard markierte Backend.</p>
            <div className="backend-list">
              {backends.length === 0 && <p className="empty">Noch keine Backends — bitte unten hinzufügen.</p>}
              {backends.map((b) => (
                <div className={"backend " + (b.online ? "on" : "off")} key={b.id}>
                  <span className="dot"></span>
                  <div className="b-main">
                    <div className="b-name">{b.name}{b.default && <span className="tag">Standard</span>}</div>
                    <div className="b-meta">{b.host}:{b.port} · {b.online ? "online" : "offline"}{b.version ? " · " + b.version.split("/")[0] : ""}</div>
                  </div>
                  <div className="b-actions">
                    {!b.default && <button className="btn sm" onClick={() => setDefault(b.id)}>Standard</button>}
                    <button className="btn sm danger" onClick={() => deleteBackend(b.id)}>Löschen</button>
                  </div>
                </div>
              ))}
            </div>
            <form className="backend-form" onSubmit={addBackend}>
              <input placeholder="Name (optional)" value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })} />
              <input placeholder="Host / IP" value={form.host} required
                onChange={(e) => setForm({ ...form, host: e.target.value })} />
              <input placeholder="Port" type="number" value={form.port} required
                onChange={(e) => setForm({ ...form, port: e.target.value })} />
              <button className="btn primary" type="submit">Hinzufügen</button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}