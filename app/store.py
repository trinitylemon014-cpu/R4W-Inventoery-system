"""TEMPORARY development store for accounts (JSON file in /instance).
Replace these functions with Turso queries in the database phase; the rest of
the app only talks to this module. Never used to hold inventory data."""
import json, os, re, threading, uuid, datetime

_lock = threading.Lock()
PATH = os.environ.get("DEV_STORE_PATH") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "instance", "dev_store.json")

def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {"users": []}

def _save(data):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, PATH)

def normalize_phone(raw):
    p = re.sub(r"[\s\-().]", "", raw or "")
    if p.startswith("00"):
        p = "+" + p[2:]
    elif p.startswith("0"):
        p = "+256" + p[1:]          # Uganda default for local numbers
    elif p.startswith("256"):
        p = "+" + p
    return p if re.fullmatch(r"\+?\d{9,15}", p) else None

def _now():
    return datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

def find_by_phone(phone):
    return next((u for u in _load()["users"] if u["phone"] == phone), None)

def add_user(name, phone, sector, pw_hash):
    with _lock:
        data = _load()
        if any(u["phone"] == phone for u in data["users"]):
            return None
        u = {"id": uuid.uuid4().hex[:10], "name": name, "phone": phone, "sector": sector,
             "pw": pw_hash, "role": "worker", "status": "pending",
             "created": _now(), "reviewed_by": None, "reviewed_at": None}
        data["users"].append(u)
        _save(data)
        return u

def list_users():
    return sorted(_load()["users"], key=lambda u: u["created"], reverse=True)

def get_user(uid):
    return next((u for u in _load()["users"] if u["id"] == uid), None)

def ensure_admin(name, phone, pw_hash):
    """Create or refresh the administrator from environment settings (runs at startup).
    The password hash is rewritten each start, so changing the env value changes the password."""
    with _lock:
        data = _load()
        u = next((x for x in data["users"] if x["phone"] == phone), None)
        if u is None:
            u = {"id": uuid.uuid4().hex[:10], "created": _now(), "reviewed_by": None, "reviewed_at": None}
            data["users"].append(u)
        u.update(name=name, phone=phone, sector="Administration", pw=pw_hash, role="admin", status="active")
        _save(data)
        return u

def count_pending():
    return sum(1 for u in _load()["users"] if u["status"] == "pending")

def set_status(uid, status, by):
    with _lock:
        data = _load()
        for u in data["users"]:
            if u["id"] == uid and u["role"] != "admin":   # admin accounts are never changed from the UI
                u["status"], u["reviewed_by"], u["reviewed_at"] = status, by, _now()
                _save(data)
                return u
    return None
