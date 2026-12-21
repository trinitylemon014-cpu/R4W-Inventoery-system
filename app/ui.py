import csv, hmac, io, secrets, time, uuid
from flask import (Blueprint, render_template, redirect, url_for, request, session,
                   flash, abort, Response)
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash
from . import preview_data as d, store, tracking, push, inventory as inv

bp = Blueprint("ui", __name__)

ADMIN_NAV = [("dashboard", "Dashboard", "speedometer2"), ("inventory", "Inventory", "box-seam"), ("track", "Track Items", "graph-up-arrow"),
             ("receiving", "Receiving", "truck"), ("issuing", "Issuing", "send"),
             ("returns", "Returns", "arrow-return-left"), ("damage", "Damage Reports", "exclamation-triangle"),
             ("adjustments", "Adjustments", "sliders"), ("reports", "Reports", "bar-chart-line"),
             ("users", "Users", "people"), ("audit", "Audit Logs", "journal-text"),
             ("settings", "Settings", "gear"), ("chat", "Chat", "chat-dots")]
WORKER_NAV = [("worker_dashboard", "Dashboard", "speedometer2"), ("worker_requests", "Take Items", "clipboard-check"),
              ("inventory", "Browse Items", "box-seam"), ("returns", "Return Items", "arrow-return-left"),
              ("damage", "Report Damage", "exclamation-triangle"), ("profile", "Profile", "person"), ("chat", "Chat", "chat-dots")]
SECTORS = ["Tailoring & fashion", "Agriculture", "Health & wellness", "Education & training",
           "Trade & retail", "Food & hospitality", "Transport & logistics", "Crafts & art", "Other"]

OPEN = {"login", "signup", "home", "switch", "logout", "forgot", "forgot_request", "chat_sw"}
WORKER_OK = {"worker_dashboard", "worker_requests", "inventory", "returns", "damage", "profile", "chat", "chat_send", "chat_poll", "chat_subscribe", "chat_delete"}

# ---- security: CSRF + login/role guard -------------------------------------
def _csrf():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]

@bp.before_request
def guard():
    if request.method == "POST" and not hmac.compare_digest(
            request.form.get("_csrf", ""), session.get("_csrf", "")):
        abort(400)
    ep = (request.endpoint or "").split(".")[-1]
    if ep in OPEN:
        return None
    if session.get("uid"):   # the account may have been erased or suspended since sign-in
        u = store.get_user(session["uid"])
        if not u or u["status"] != "active":
            session.clear()
            flash("Please sign in again.", "err")
            return redirect(url_for("ui.login"))
        session["role"], session["name"] = u["role"], u["name"]
    role = session.get("role")
    if not role:
        return redirect(url_for("ui.login"))
    if role != "admin" and ep not in WORKER_OK:
        flash("That page is for administrators only.", "err")
        return redirect(url_for("ui.worker_dashboard"))

@bp.app_errorhandler(400)
def bad_request(_):
    return render_template("error.html", msg="Your session expired or the form was invalid. Go back and try again."), 400

@bp.app_errorhandler(413)
def too_big(_):
    return render_template("error.html", msg="That file is too large. The limit is 5 MB. Split it into smaller files."), 413

def reserved_codes():
    return {c for c, *_ in d.items()}          # sample codes (preview mode only)

def catalog():
    """(code, name, category, qty, status) of ACTIVE items, for dropdowns on other pages."""
    real = [(i["code"], i["name"], i["category"], i["qty"], store.status_of(i)) for i in store.list_items() if i["active"]]
    return list(d.items()) + real

def me():
    return session.get("name", "Admin")

@bp.app_errorhandler(404)
def not_found(_):
    return render_template("error.html", msg="We could not find that page or record."), 404

@bp.app_context_processor
def shell():
    role = session.get("role", "admin")
    name = session.get("name") or ("Worker" if role == "worker" else "Admin")
    initials = "".join(w[0] for w in name.split()[:2]).upper() or "U"
    return {"role": role, "nav": WORKER_NAV if role == "worker" else ADMIN_NAV,
            "preview": d.PREVIEW, "me_name": name, "me_initials": initials,
            "pending_count": store.count_pending() if role == "admin" else 0,
            "endpoint": request.endpoint.split(".")[-1] if request.endpoint else "",
            "csrf": lambda: Markup('<input type="hidden" name="_csrf" value="%s">' % _csrf())}

def page(tpl, **kw):
    return render_template(tpl, **kw)

# ---- recovery codes --------------------------------------------------------
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O or 1/I/L

def new_code():
    c = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return "-".join((c[:4], c[4:8], c[8:]))

def clean_code(raw):
    return "".join(ch for ch in (raw or "").upper() if ch.isalnum())

def issue_recovery(uid):
    code = new_code()
    store.update_user(uid, recovery=generate_password_hash(clean_code(code)))
    return code

def code_matches(u, code):
    if u.get("recovery") and check_password_hash(u["recovery"], code):
        return True
    return bool(u.get("temp") and time.time() < u.get("temp_until", 0)
                and check_password_hash(u["temp"], code))

# ---- auth ------------------------------------------------------------------
@bp.route("/")
def home():
    return redirect(url_for("ui.login"))

@bp.route("/login", methods=["GET", "POST"])
def login():
    error, ident = None, ""
    if request.method == "POST":
        ident = request.form.get("username", "").strip()
        pw = request.form.get("password", "")
        u = store.find_by_phone(store.normalize_phone(ident) or "")
        if u:
            if not check_password_hash(u["pw"], pw):
                error = "Incorrect phone number or password."
            elif u["status"] == "pending":
                error = "Your account is waiting for administrator approval. You will be able to sign in once it is approved."
            elif u["status"] == "rejected":
                error = "Your sign-up was not approved. Please contact the administrator."
            elif u["status"] == "suspended":
                error = "Your account is suspended. Please contact the administrator."
            else:
                session.clear()
                session.update(role=u["role"], name=u["name"], uid=u["id"])
                return redirect(url_for("ui.dashboard" if u["role"] == "admin" else "ui.worker_dashboard"))
        elif d.PREVIEW and ident:   # demo login, preview mode only
            session.clear()
            session.update(role="worker" if ident.lower().startswith("w") else "admin",
                           name="Worker" if ident.lower().startswith("w") else "Admin")
            return redirect(url_for("ui.worker_dashboard" if session["role"] == "worker" else "ui.dashboard"))
        else:
            error = "Incorrect phone number or password."
    return page("login.html", error=error, ident=ident)

@bp.route("/signup", methods=["GET", "POST"])
def signup():
    errors, f = {}, request.form
    if request.method == "POST":
        name = " ".join((f.get("name") or "").split())
        phone = store.normalize_phone(f.get("phone"))
        sector = f.get("sector", "")
        other = (f.get("sector_other") or "").strip()
        pw, pw2 = f.get("password", ""), f.get("confirm", "")
        if len(name) < 2 or len(name) > 80 or not any(c.isalpha() for c in name):
            errors["name"] = "Enter your full name."
        if not phone:
            errors["phone"] = "Enter a valid phone number, for example 0772 123456 or +256772123456."
        if sector not in SECTORS:
            errors["sector"] = "Choose your sector of work."
        elif sector == "Other" and not (2 <= len(other) <= 60):
            errors["sector_other"] = "Tell us your sector of work."
        if len(pw) < 8:
            errors["password"] = "Use at least 8 characters."
        elif pw != pw2:
            errors["confirm"] = "The passwords do not match."
        if not errors:
            u = store.add_user(name, phone, other if sector == "Other" else sector,
                               generate_password_hash(pw))
            if not u:
                errors["phone"] = "An account with this phone number already exists. Sign in, or contact the administrator."
            else:
                return page("recovery_code.html", code=issue_recovery(u["id"]),
                            note="Your sign-up was sent. You can sign in once an administrator approves it.")
    return page("signup.html", errors=errors, form=f, sectors=SECTORS)

@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    error, f = None, request.form
    if request.method == "POST":
        u = store.find_by_phone(store.normalize_phone(f.get("phone")) or "")
        pw = f.get("password", "")
        if len(pw) < 8:
            error = "Use at least 8 characters for the new password."
        elif pw != f.get("confirm", ""):
            error = "The passwords do not match."
        elif not u or u["role"] == "admin" or not code_matches(u, clean_code(f.get("code"))):
            error = "The phone number or code is incorrect, or the code has expired."
        else:
            store.update_user(u["id"], pw=generate_password_hash(pw), temp=None, temp_until=0, reset_request=None)
            session.clear()
            return page("recovery_code.html", code=issue_recovery(u["id"]),
                        note="Your password was changed. Your old code no longer works.")
    return page("forgot.html", ask=False, error=error, form=f)

@bp.route("/forgot/request", methods=["GET", "POST"])
def forgot_request():
    error, f = None, request.form
    if request.method == "POST":
        name = " ".join(f.get("name", "").split())[:80]
        phone = store.normalize_phone(f.get("phone"))
        sector = " ".join(f.get("sector", "").split())[:60]
        if not (name and phone and sector):
            error = "Fill in your name, a valid phone number and your sector."
        else:
            u = store.find_by_phone(phone)
            if u and u["role"] != "admin":
                store.update_user(u["id"], reset_request={"name": name, "sector": sector, "at": store._now()})
            flash("If that number has an account, your request was sent. The administrator will call you with a reset code.", "ok")
            return redirect(url_for("ui.forgot"))
    return page("forgot.html", ask=True, error=error, form=f)

@bp.route("/users/<uid>/reset/<decision>", methods=["POST"])
def reset_decision(uid, decision):   # admin only (enforced by guard)
    u = store.get_user(uid)
    if not u or u["role"] == "admin" or not u.get("reset_request") or decision not in ("approve", "reject"):
        abort(404)
    if decision == "reject":
        store.update_user(uid, reset_request=None)
        flash("Reset request from %s was rejected." % u["name"], "ok")
    else:
        code = new_code()
        store.update_user(uid, temp=generate_password_hash(clean_code(code)),
                          temp_until=time.time() + 86400, reset_request=None)
        flash("Call %s on %s and give them this one-time code: %s. It works for 24 hours and is shown only once."
              % (u["name"], u["phone"], code), "ok")
    return redirect(url_for("ui.users"))

@bp.route("/logout")
def logout():
    push.unsubscribe(session.get("push"))   # stop pop-ups on a signed-out device
    session.clear()
    return redirect(url_for("ui.login"))

@bp.route("/switch/<role>")
def switch(role):
    if not d.PREVIEW:
        abort(404)
    session.update(role="worker" if role == "worker" else "admin", name="Worker" if role == "worker" else "Admin")
    return redirect(url_for("ui.worker_dashboard" if role == "worker" else "ui.dashboard"))

# ---- user management -------------------------------------------------------
@bp.route("/users")
def users():
    stored = store.list_users()
    rows = [dict(id=None, name=n, contact=e, sector="—", role=r, status=s) for n, e, r, s in d.users()]
    label = {"pending": "Pending", "active": "Active", "rejected": "Rejected", "suspended": "Suspended"}
    rows += [dict(id=u["id"], name=u["name"], contact=u["phone"], sector=u["sector"],
                  role=u["role"].title(), status=label[u["status"]], raw=u["status"]) for u in stored]
    pending = [u for u in stored if u["status"] == "pending"]
    resets = [u for u in stored if u.get("reset_request")]
    return page("users.html", rows=rows, pending=pending, resets=resets)

ACTIONS = {"approve": ("active", "approved"), "reject": ("rejected", "rejected"),
           "suspend": ("suspended", "suspended"), "reactivate": ("active", "reactivated")}

@bp.route("/users/<uid>/<action>", methods=["POST"])
def user_action(uid, action):
    if action not in ACTIONS:
        abort(404)
    target = store.get_user(uid)
    if not target:
        abort(404)
    if target["role"] == "admin":
        flash("Administrator accounts are managed in Render settings and cannot be changed here.", "err")
        return redirect(url_for("ui.users"))
    u = store.set_status(uid, ACTIONS[action][0], session.get("name", "Admin"))
    flash("%s was %s." % (u["name"], ACTIONS[action][1]), "ok")
    return redirect(url_for("ui.users"))

# ---- dashboards & modules --------------------------------------------------
@bp.route("/dashboard")
def dashboard():
    st = d.stats()
    if not d.PREVIEW:
        live = [i for i in store.list_items() if i["active"]]
        st = {"total": len(live), "available": sum(i["qty"] for i in live), "issued": 0,
              "low": sum(1 for i in live if store.status_of(i) in ("Low Stock", "Out of Stock")),
              "workers": store.count_active_workers(), "pending": store.count_pending()}
    return page("dashboard.html", s=st, mv=d.movement(), dist=d.distribution())

@bp.route("/worker")
def worker_dashboard():
    st, activity = d.worker_stats(), d.activity()
    if not d.PREVIEW:
        takes = store.takes_by(session.get("uid"))
        st = {"available": sum(i["qty"] for i in store.list_items() if i["active"]),
              "requests": len(takes), "issued": sum(t["qty"] for t in takes), "returns": len(store.returns_list(session.get("uid")))}
        activity = [("Took %g of %s" % (t["qty"], t["name"]), t["time"]) for t in takes[:5]]
    return page("worker_dashboard.html", s=st, activity=activity)

PER_PAGE = 10

def inventory_rows():
    rows = [dict(code=i["code"], name=i["name"], category=i["category"], qty=i["qty"], unit=i["unit"],
                 min=i["min_level"], location=i["location"], description=i["description"],
                 status=store.status_of(i), active=i["active"], sample=False, seq=n)
            for n, i in enumerate(store.list_items())]
    rows += [dict(code=c, name=n, category=cat, qty=q, unit="pcs", min=5, location="Main store", description="",
                  status=st, active=True, sample=True, seq=-1) for c, n, cat, q, st in d.items()]
    return rows

@bp.route("/inventory")
def inventory():
    is_admin = session.get("role") == "admin"
    a = {k: (request.args.get(k) or "").strip() for k in ("q", "category", "status", "sort")}
    try:
        pg = max(1, int(request.args.get("page", 1)))
    except ValueError:
        pg = 1
    rows = inventory_rows()
    cats = sorted({r["category"] for r in rows} | set(store.category_names()), key=str.lower)
    if a["status"] == "Inactive" and is_admin:
        rows = [r for r in rows if not r["active"]]
    else:
        rows = [r for r in rows if r["active"] and (not a["status"] or r["status"] == a["status"])]
    if a["category"]:
        rows = [r for r in rows if r["category"].lower() == a["category"].lower()]
    if a["q"]:
        q = a["q"].lower()
        rows = [r for r in rows if any(q in str(r[k]).lower() for k in ("name", "code", "category", "description", "location"))]
    if a["sort"] == "newest":
        rows.sort(key=lambda r: r["seq"], reverse=True)      # items are stored oldest-first
    elif a["sort"] == "stock":
        rows.sort(key=lambda r: r["qty"])
    else:
        rows.sort(key=lambda r: r["name"].lower())
    total = len(rows)
    pages = max(1, -(-total // PER_PAGE))
    pg = min(pg, pages)
    shown = rows[(pg - 1) * PER_PAGE: pg * PER_PAGE]
    return page("inventory.html", rows=shown, total=total, pg=pg, pages=pages, a=a, cats=cats,
                first=(pg - 1) * PER_PAGE + 1 if total else 0, last=(pg - 1) * PER_PAGE + len(shown),
                args={k: v for k, v in a.items() if v},
                has_any=bool(inventory_rows()))

def _vals(src):
    return {k: ("" if v is None else v) for k, v in dict(src).items()}

def _item_form(existing):
    errors, vals = {}, _vals(existing) if existing else {"unit": "pcs", "condition": "Good"}
    if request.method == "POST":
        vals = _vals(request.form)
        raw = dict(request.form)
        cat = request.form.get("category", "")
        if cat == "__new__":
            cat = request.form.get("new_category", "")
        raw["category"] = cat
        if existing:
            raw["code"], raw["qty"] = existing["code"], existing["qty"]   # stock never edited here
        clean, errors = inv.validate_item(raw)
        if "category" in errors and request.form.get("category") == "__new__":
            errors["new_category"] = errors.pop("category")
        if not errors:
            if existing:
                store.update_item(existing["code"], clean, me())
                flash("%s was updated." % clean["name"], "ok")
                return redirect(url_for("ui.inventory"))
            item, err = store.add_item(clean, me(), reserved_codes())
            if err:
                errors["code"] = err
            else:
                flash("%s was added to inventory as %s." % (item["name"], item["code"]), "ok")
                return redirect(url_for("ui.item_new") if request.form.get("again") else url_for("ui.inventory"))
    cats = store.category_names()
    if vals.get("category") and vals["category"] not in cats + ["__new__"]:
        cats.append(vals["category"])
    units = inv.UNITS + ([vals["unit"]] if vals.get("unit") and vals["unit"] not in inv.UNITS else [])
    return page("item_form.html", item=existing, v=vals, errors=errors, cats=sorted(cats, key=str.lower),
                units=units, conditions=inv.CONDITIONS, next_code=store.peek_next_code(reserved_codes()))

@bp.route("/inventory/new", methods=["GET", "POST"])
def item_new():
    return _item_form(None)

@bp.route("/inventory/<code>/edit", methods=["GET", "POST"])
def item_edit(code):
    it = store.get_item(code)
    if not it:
        abort(404)
    return _item_form(it)

@bp.route("/inventory/<code>/toggle", methods=["POST"])
def item_toggle(code):
    it = store.get_item(code)
    if not it:
        abort(404)
    store.set_item_active(code, not it["active"], me())
    flash("%s was %s." % (it["name"], "deactivated. Its history is kept." if it["active"] else "reactivated."), "ok")
    return redirect(url_for("ui.inventory"))

@bp.route("/categories", methods=["GET", "POST"])
def categories():
    error, name = None, ""
    if request.method == "POST":
        name = " ".join((request.form.get("name") or "").split())
        if not (2 <= len(name) <= 40 and any(c.isalnum() for c in name)):
            error = "Category name must be 2 to 40 characters."
        else:
            _, error = store.add_category(name, me())
            if not error:
                flash("Category “%s” was created." % name, "ok")
                return redirect(url_for("ui.categories"))
    return page("categories.html", cats=store.categories(), error=error, name=name)

@bp.route("/categories/<cid>/delete", methods=["POST"])
def category_delete(cid):
    err = store.delete_category(cid, me())
    flash(err or "Category deleted.", "err" if err else "ok")
    return redirect(url_for("ui.categories"))

@bp.route("/inventory/import", methods=["GET", "POST"])
def import_items():
    if request.method != "POST":
        return page("import.html", pv=None, error=None)
    f = request.files.get("file")
    if not f or not f.filename:
        return page("import.html", pv=None, error="Choose a file to upload.")
    data = f.read(inv.MAX_BYTES + 1)
    if len(data) > inv.MAX_BYTES:
        return page("import.html", pv=None, error="That file is larger than 5 MB. Split it into smaller files.")
    try:
        table, note = inv.read_table(f.filename, data)
        recs = inv.to_records(table)
    except inv.FileProblem as e:
        return page("import.html", pv=None, error=str(e))
    existing = {i["code"] for i in store.list_items()} | reserved_codes()
    pv = inv.preview(recs, existing, store.category_names(), store.list_items())
    token = uuid.uuid4().hex
    store.save_import(token, {"filename": f.filename[:120], "rows": pv["ok"], "by": me()})
    session["import_token"] = token
    return page("import.html", pv=pv, note=note, token=token, filename=f.filename[:120], error=None)

@bp.route("/inventory/import/confirm", methods=["POST"])
def import_confirm():
    token = request.form.get("token", "")
    if not token or token != session.get("import_token"):
        flash("That import is no longer valid. Upload the file again.", "err")
        return redirect(url_for("ui.import_items"))
    payload = store.load_import(token)
    if not payload:
        flash("That import expired. Upload the file again.", "err")
        return redirect(url_for("ui.import_items"))
    added, skipped = store.bulk_add(payload["rows"], me(), reserved_codes())
    store.drop_import(token)
    session.pop("import_token", None)
    msg = "Imported %d item%s." % (added, "" if added == 1 else "s")
    if skipped:
        msg += " %d skipped: %s" % (len(skipped), "; ".join("%s (%s)" % x for x in skipped[:3]))
    flash(msg, "ok" if added else "err")
    return redirect(url_for("ui.inventory"))

@bp.route("/inventory/import/template.csv")
def import_template():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(inv.TEMPLATE_HEADER)
    w.writerows(inv.TEMPLATE_ROWS)
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=inventory_import_template.csv"})

@bp.route("/track")
@bp.route("/track/<code>")
def track(code=None):
    try:
        days = int(request.args.get("days", 180))
    except ValueError:
        days = 180
    if days not in [p[0] for p in tracking.PERIODS]:
        days = 180
    if request.args.get("code"):          # selector form (GET) -> clean URL
        return redirect(url_for("ui.track", code=request.args["code"], days=days))
    sel = None
    if code:
        sel = tracking.detail(code, days)
        if not sel:
            abort(404)
    return page("track.html", items=catalog(), sel=sel, days=days, periods=tracking.PERIODS)

@bp.route("/receiving")
def receiving():
    return page("receiving.html", items=catalog())

def check_destination():
    """Destination is mandatory on every outgoing transaction (server-side check)."""
    dest = (request.form.get("destination") or "").strip()
    if len(dest) < 2:
        return None, "Destination is required. Enter where the item is going."
    return dest[:200], None

@bp.route("/issuing", methods=["GET", "POST"])
def issuing():
    error = ok = None
    if request.method == "POST":
        dest, error = check_destination()
        if not error:
            ok = "Destination recorded. Saving to the database is connected in the next phase."
    return page("issuing.html", items=catalog(), error=error, ok=ok, form=request.form)

def stock_form():
    """Common fields of the return and damage forms. Item values are "holder|code"."""
    u = store.get_user(session.get("uid"))
    if not u:
        abort(403)
    admin = u["role"] == "admin"
    holder, _, code = request.form.get("item", "").partition("|")
    if holder and not admin and holder != u["id"]:
        abort(403)
    try:
        qty = round(float(request.form.get("qty", "")), 2)
    except ValueError:
        qty = 0
    return u, admin, holder, code, qty

@bp.route("/returns", methods=["GET", "POST"])
def returns():
    u, admin, holder, code, qty = stock_form()
    error = None
    if request.method == "POST":
        error = store.return_item(holder, code, qty, u["name"])
        if not error:
            flash("Return recorded.", "ok")
            return redirect(url_for("ui.returns"))
    mine = None if admin else u["id"]
    rows = [(t["name"] + (" (%s)" % t["who"] if admin else ""), t["qty"], "Good", t["time"], "Returned")
            for t in store.returns_list(mine)]
    options = [("%s|%s" % (h["uid"], h["code"]), "%s: %g with %s" % (h["name"], h["qty"], h["who"] if admin else "you"))
               for h in store.held(mine)]
    return page("returns.html", rows=rows, options=options, error=error,
                show=bool(error) or "new" in request.args)

@bp.route("/damage", methods=["GET", "POST"])
def damage():
    u, admin, holder, code, qty = stock_form()
    error = None
    if request.method == "POST":
        reason = request.form.get("reason", "").strip()[:200]
        error = store.report_damage(holder, code, qty, reason, u["id"], u["name"]) if reason else "Say what happened."
        if not error:
            flash("Damage reported. The administrator will review it.", "ok")
            return redirect(url_for("ui.damage"))
    mine = None if admin else u["id"]
    options = [("%s|%s" % (h["uid"], h["code"]), "%s: %g with %s" % (h["name"], h["qty"], h["who"] if admin else "you"))
               for h in store.held(mine)]
    options += [("|" + i["code"], "%s: %g in the store" % (i["name"], i["qty"]))
                for i in store.list_items() if i["active"] and i["qty"] > 0]
    return page("damage.html", rows=store.damage_list(mine), options=options, error=error,
                show=bool(error) or "new" in request.args)

@bp.route("/damage/<rid>/<decision>", methods=["POST"])
def damage_decision(rid, decision):   # admin only (enforced by guard)
    if decision not in ("approve", "reject"):
        abort(404)
    error = store.decide_damage(rid, decision == "approve", me())
    flash(error or "Damage report %s." % ("approved" if decision == "approve" else "rejected"), "err" if error else "ok")
    return redirect(url_for("ui.damage"))

@bp.route("/adjustments")
def adjustments():
    return page("adjustments.html", items=catalog())

@bp.route("/reports")
def reports():
    return page("reports.html", cats=d.categories(), top=d.top_items())

@bp.route("/audit")
def audit():
    rows = [(a["user"], a["action"], a["time"]) for a in store.audit_list()] + list(d.audit())
    return page("audit.html", rows=rows)

@bp.route("/settings")
def settings():
    return page("settings.html")

@bp.route("/my-requests", methods=["GET", "POST"])
def worker_requests():
    """Workers record what they take. No approval needed."""
    u = store.get_user(session.get("uid"))
    if not u or u["status"] != "active":
        abort(403)
    error, f = None, request.form
    if request.method == "POST":
        dest, error = check_destination()
        purpose = f.get("purpose", "").strip()[:200]
        try:
            qty = round(float(f.get("qty", "")), 2)
        except ValueError:
            qty = 0
        if not error and not purpose:
            error = "Enter the purpose."
        if not error:
            error = store.take_item(f.get("item", ""), qty, u["id"], u["name"], dest, purpose)
        if not error:
            flash("Recorded. You can take the item now.", "ok")
            return redirect(url_for("ui.worker_requests"))
    items = [i for i in store.list_items() if i["active"] and i["qty"] > 0]
    return page("worker_requests.html", rows=store.takes_by(u["id"]), items=items, error=error, form=f)

@bp.route("/profile", methods=["GET", "POST"])
def profile():
    u = store.get_user(session.get("uid"))
    if request.method == "POST" and u and u["role"] != "admin":
        f = request.form
        if not check_password_hash(u["pw"], f.get("current", "")):
            flash("Your current password is incorrect.", "err")
        elif f.get("do") == "code":
            return page("recovery_code.html", code=issue_recovery(u["id"]),
                        note="This replaces any earlier recovery code.")
        elif len(f.get("new", "")) < 8:
            flash("Use at least 8 characters for the new password.", "err")
        else:
            store.update_user(u["id"], pw=generate_password_hash(f["new"]))
            flash("Your password was updated.", "ok")
        return redirect(url_for("ui.profile"))
    return page("profile.html")

from . import chat  # noqa: E402,F401  (registers the chat routes)
