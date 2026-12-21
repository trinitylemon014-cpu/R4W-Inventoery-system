"""The app's data. Saved in Turso when TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are set,
otherwise in a local JSON file (for development only)."""
import json, os, re, threading, uuid, datetime
from . import turso

_lock = threading.Lock()
PATH = os.environ.get("DEV_STORE_PATH") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "instance", "dev_store.json")

DEFAULT_CATS = ["Equipment", "Fabric", "Material", "Tool", "Supplies"]

def _slug(n):
    return re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")

def _load():
    try:
        if turso.ON:
            data = json.loads(turso.load("{}"))
        else:
            with open(PATH, encoding="utf-8") as f:
                data = json.load(f)
    except (FileNotFoundError, ValueError):
        if turso.ON:
            raise            # never overwrite the database because of a bad read
        data = {}
    for k in ("users", "items", "txns", "audit"):
        data.setdefault(k, [])
    if "categories" not in data:
        data["categories"] = [{"id": _slug(n), "name": n} for n in DEFAULT_CATS]
    return data

def _save(data):
    if turso.ON:
        return turso.save(json.dumps(data))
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


# --- password recovery ---
def update_user(uid, **fields):
    with _lock:
        data = _load()
        u = next((x for x in data["users"] if x["id"] == uid), None)
        if u:
            u.update(fields)
            _save(data)
        return u

# ===================== inventory (TEMPORARY, replaced by Turso) =====================
IMPORT_DIR = os.path.join(os.path.dirname(PATH), "imports")

def _log(data, user, action):
    data["audit"].append({"user": user, "action": action, "time": _now()})

def audit_list():
    return list(reversed(_load()["audit"]))[:300]

def status_of(i):
    if not i.get("active", True):
        return "Inactive"
    if i["qty"] <= 0:
        return "Out of Stock"
    return "Low Stock" if i["qty"] <= i["min_level"] else "In Stock"

def list_items():
    return _load()["items"]

def get_item(code):
    return next((i for i in _load()["items"] if i["code"].upper() == (code or "").upper()), None)

def txns_for(code):
    return [t for t in _load()["txns"] if t["code"].upper() == code.upper()]

def count_active_workers():
    return sum(1 for u in _load()["users"] if u["role"] == "worker" and u["status"] == "active")

def category_names():
    return [c["name"] for c in _load()["categories"]]

def categories():
    data = _load()
    out = []
    for c in sorted(data["categories"], key=lambda c: c["name"].lower()):
        n = sum(1 for i in data["items"] if _slug(i["category"]) == c["id"])
        out.append({"id": c["id"], "name": c["name"], "count": n})
    return out

def _ensure_cat(data, name):
    for c in data["categories"]:
        if c["id"] == _slug(name):
            return c["name"]
    data["categories"].append({"id": _slug(name), "name": name})
    return name

def add_category(name, by):
    with _lock:
        data = _load()
        if any(c["id"] == _slug(name) for c in data["categories"]):
            return None, "A category with that name already exists."
        _ensure_cat(data, name)
        _log(data, by, "Created category: " + name)
        _save(data)
        return name, None

def delete_category(cid, by):
    with _lock:
        data = _load()
        cat = next((c for c in data["categories"] if c["id"] == cid), None)
        if not cat:
            return "Category not found."
        n = sum(1 for i in data["items"] if _slug(i["category"]) == cid)
        if n:
            return "%d item(s) still use this category, so it cannot be deleted." % n
        data["categories"].remove(cat)
        _log(data, by, "Deleted category: " + cat["name"])
        _save(data)
        return None

def next_code(data, reserved=()):
    nums = [int(m.group(1)) for c in [i["code"] for i in data["items"]] + list(reserved)
            for m in [re.fullmatch(r"RF(\d+)", c.upper())] if m]
    return "RF%03d" % (max(nums, default=0) + 1)

def peek_next_code(reserved=()):
    return next_code(_load(), reserved)

def _make_item(data, f, by, reserved):
    taken = {i["code"].upper() for i in data["items"]} | {c.upper() for c in reserved}
    code = f.get("code") or next_code(data, reserved)
    if code.upper() in taken:
        return "Item code %s already exists." % code
    now = _now()
    it = {"code": code.upper(), "name": f["name"], "category": _ensure_cat(data, f["category"]),
          "description": f.get("description", ""), "unit": f.get("unit") or "pcs",
          "opening_qty": f["qty"], "qty": f["qty"], "min_level": f.get("min_level", 0),
          "location": f.get("location", ""), "supplier": f.get("supplier", ""),
          "price": f.get("price"), "condition": f.get("condition") or "Good",
          "active": True, "created": now, "updated": now}
    data["items"].append(it)
    if it["qty"] > 0:   # every stock balance has a matching movement record
        data["txns"].append({"code": it["code"], "date": datetime.date.today().isoformat(), "type": "Received",
                             "qty": it["qty"], "balance": it["qty"], "who": by, "place": "Opening stock"})
    return it

def add_item(f, by, reserved=frozenset()):
    with _lock:
        data = _load()
        r = _make_item(data, f, by, reserved)
        if isinstance(r, str):
            return None, r
        _log(data, by, "Added inventory item %s - %s" % (r["code"], r["name"]))
        _save(data)
        return r, None

def bulk_add(rows, by, reserved=frozenset()):
    """All-or-nothing save of many rows; rows that clash are skipped and reported."""
    with _lock:
        data = _load()
        added, skipped = 0, []
        for f in rows:
            r = _make_item(data, f, by, reserved)
            if isinstance(r, str):
                skipped.append((f.get("code") or f["name"], r))
            else:
                added += 1
        if added:
            _log(data, by, "Imported %d inventory item(s) from file" % added)
            _save(data)
        return added, skipped

def update_item(code, f, by):
    with _lock:
        data = _load()
        it = next((i for i in data["items"] if i["code"].upper() == code.upper()), None)
        if not it:
            return None
        it.update(name=f["name"], category=_ensure_cat(data, f["category"]), description=f.get("description", ""),
                  unit=f.get("unit") or "pcs", min_level=f.get("min_level", 0), location=f.get("location", ""),
                  supplier=f.get("supplier", ""), price=f.get("price"), condition=f.get("condition") or "Good",
                  updated=_now())
        _log(data, by, "Edited inventory item %s - %s" % (it["code"], it["name"]))
        _save(data)
        return it

def set_item_active(code, active, by):
    with _lock:
        data = _load()
        it = next((i for i in data["items"] if i["code"].upper() == code.upper()), None)
        if not it:
            return None
        it["active"], it["updated"] = active, _now()
        _log(data, by, "%s inventory item %s - %s" % ("Reactivated" if active else "Deactivated", it["code"], it["name"]))
        _save(data)
        return it

def take_item(code, qty, uid, who, dest, purpose):
    """Record a worker's take and reduce stock in one step, so stock can't go below zero."""
    with _lock:
        data = _load()
        it = next((i for i in data["items"] if i["code"] == code and i.get("active", True)), None)
        if not it:
            return "Choose an item."
        if qty < 1 or qty > it["qty"]:
            return "Enter a quantity from 1 to %d." % it["qty"] if it["qty"] > 0 else "That item is out of stock."
        it["qty"] -= qty
        it["updated"] = _now()
        data["txns"].append({"code": code, "date": datetime.date.today().isoformat(), "type": "Issued",
                             "qty": qty, "balance": it["qty"], "who": who, "place": dest, "uid": uid,
                             "name": it["name"], "purpose": purpose, "time": _now()})
        _log(data, who, "Took %d %s of %s - %s to %s (%s)" % (qty, it["unit"], code, it["name"], dest, purpose))
        _save(data)
    return None

def takes_by(uid):
    return [t for t in reversed(_load()["txns"]) if t.get("uid") == uid]

# --- pending import previews (files in instance/imports, removed after 1 hour) ---
def save_import(token, payload):
    os.makedirs(IMPORT_DIR, exist_ok=True)
    import time
    for fn in os.listdir(IMPORT_DIR):
        fp = os.path.join(IMPORT_DIR, fn)
        if time.time() - os.path.getmtime(fp) > 3600:
            os.remove(fp)
    with open(os.path.join(IMPORT_DIR, token + ".json"), "w", encoding="utf-8") as f:
        json.dump(payload, f)

def load_import(token):
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        return None
    try:
        with open(os.path.join(IMPORT_DIR, token + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return None

def drop_import(token):
    if re.fullmatch(r"[0-9a-f]{32}", token or ""):
        try:
            os.remove(os.path.join(IMPORT_DIR, token + ".json"))
        except FileNotFoundError:
            pass
