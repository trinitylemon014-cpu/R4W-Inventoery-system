"""Keeps the app's data in Turso, so it survives redeploys (SQL over HTTP, no extra packages)."""
import json, os, urllib.request

URL = os.environ.get("TURSO_DATABASE_URL", "").strip().replace("libsql://", "https://").rstrip("/")
TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
ON = bool(URL and TOKEN)

_cache = None      # (json text, version): avoids a network read on every page
_ready = False
FIELDS = ("id", "name", "phone", "sector", "role", "status", "created")

def run(*statements):
    """Run (sql, args) statements in order. Raises if any of them fails."""
    def arg(v):
        if v is None:
            return {"type": "null"}
        return {"type": "integer" if isinstance(v, int) else "text", "value": str(v)}
    reqs = [{"type": "execute", "stmt": {"sql": q, "args": [arg(v) for v in a]}} for q, a in statements]
    req = urllib.request.Request(
        URL + "/v2/pipeline", json.dumps({"requests": reqs + [{"type": "close"}]}).encode(),
        {"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        results = json.load(r)["results"]
    for x in results:
        if x["type"] != "ok":
            raise RuntimeError("Turso error: %s" % x.get("error", {}).get("message"))
    return [x["response"]["result"] for x in results[:len(statements)]]

def load(first_value):
    """Return the stored JSON text. An unreachable database raises; it is never treated as empty."""
    global _cache, _ready
    if _cache is None:
        if not _ready:
            run(("CREATE TABLE IF NOT EXISTS app_data (id INTEGER PRIMARY KEY, body TEXT NOT NULL, ver INTEGER NOT NULL)", ()),
                ("CREATE TABLE IF NOT EXISTS workers (id TEXT PRIMARY KEY, name TEXT, phone TEXT, sector TEXT, role TEXT, status TEXT, created TEXT)", ()),
                ("INSERT OR IGNORE INTO app_data (id, body, ver) VALUES (1, ?, 0)", (first_value,)))
            _ready = True
        row = run(("SELECT body, ver FROM app_data WHERE id = 1", ()))[0]["rows"][0]
        _cache = (row[0]["value"], int(row[1]["value"]))
    return _cache[0]

def save(body):
    global _cache
    ver = _cache[1]
    try:
        done = run(("UPDATE app_data SET body = ?, ver = ? WHERE id = 1 AND ver = ?", (body, ver + 1, ver)))[0]
    except Exception:
        _cache = None
        raise
    if done["affected_row_count"] != 1:      # another copy of the app saved first
        _cache = None
        raise RuntimeError("The data changed while saving. Please try again.")
    old, new = json.loads(_cache[0]).get("users"), json.loads(body).get("users", [])
    _cache = (body, ver + 1)
    if old != new or ver == 0:               # keep the readable workers table up to date
        run(("DELETE FROM workers", ()),
            *[("INSERT OR REPLACE INTO workers VALUES (?,?,?,?,?,?,?)", tuple(u.get(k) for k in FIELDS)) for u in new])
