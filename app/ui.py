import hmac, secrets
from flask import (Blueprint, render_template, redirect, url_for, request, session,
                   flash, abort)
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash
from . import preview_data as d, store, tracking

bp = Blueprint("ui", __name__)

ADMIN_NAV = [("dashboard", "Dashboard", "speedometer2"), ("inventory", "Inventory", "box-seam"), ("track", "Track Items", "graph-up-arrow"),
             ("receiving", "Receiving", "truck"), ("issuing", "Issuing", "send"),
             ("returns", "Returns", "arrow-return-left"), ("damage", "Damage Reports", "exclamation-triangle"),
             ("adjustments", "Adjustments", "sliders"), ("reports", "Reports", "bar-chart-line"),
             ("users", "Users", "people"), ("audit", "Audit Logs", "journal-text"),
             ("settings", "Settings", "gear")]
WORKER_NAV = [("worker_dashboard", "Dashboard", "speedometer2"), ("worker_requests", "My Requests", "clipboard-check"),
              ("inventory", "Browse Items", "box-seam"), ("returns", "Return Items", "arrow-return-left"),
              ("damage", "Report Damage", "exclamation-triangle"), ("profile", "Profile", "person")]
SECTORS = ["Tailoring & fashion", "Agriculture", "Health & wellness", "Education & training",
           "Trade & retail", "Food & hospitality", "Transport & logistics", "Crafts & art", "Other"]

OPEN = {"login", "signup", "home", "switch", "logout"}
WORKER_OK = {"worker_dashboard", "worker_requests", "inventory", "returns", "damage", "profile"}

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
    role = session.get("role")
    if not role:
        return redirect(url_for("ui.login"))
    if role != "admin" and ep not in WORKER_OK:
        flash("That page is for administrators only.", "err")
        return redirect(url_for("ui.worker_dashboard"))

@bp.app_errorhandler(400)
def bad_request(_):
    return render_template("error.html", msg="Your session expired or the form was invalid. Go back and try again."), 400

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
                flash("Thank you, %s. Your sign-up has been sent. An administrator will review it, and you can sign in once it is approved." % name.split()[0], "ok")
                return redirect(url_for("ui.login"))
    return page("signup.html", errors=errors, form=f, sectors=SECTORS)

@bp.route("/logout")
def logout():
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
    return page("users.html", rows=rows, pending=pending)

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
    return page("dashboard.html", s=d.stats(), mv=d.movement(), dist=d.distribution())

@bp.route("/worker")
def worker_dashboard():
    return page("worker_dashboard.html", s=d.worker_stats(), activity=d.activity())

@bp.route("/inventory")
def inventory():
    return page("inventory.html", items=d.items())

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
    return page("track.html", items=d.items(), sel=sel, days=days, periods=tracking.PERIODS)

@bp.route("/receiving")
def receiving():
    return page("receiving.html", items=d.items())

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
    return page("issuing.html", items=d.items(), error=error, ok=ok, form=request.form)

@bp.route("/returns")
def returns():
    return page("returns.html", rows=d.returns())

@bp.route("/damage")
def damage():
    return page("damage.html", rows=d.damaged())

@bp.route("/adjustments")
def adjustments():
    return page("adjustments.html", items=d.items())

@bp.route("/reports")
def reports():
    return page("reports.html", cats=d.categories(), top=d.top_items())

@bp.route("/audit")
def audit():
    return page("audit.html", rows=d.audit())

@bp.route("/settings")
def settings():
    return page("settings.html")

@bp.route("/my-requests", methods=["GET", "POST"])
def worker_requests():
    error = ok = None
    if request.method == "POST":
        dest, error = check_destination()
        if not error:
            ok = "Destination recorded. Saving to the database is connected in the next phase."
    return page("worker_requests.html", rows=d.requests(), items=d.items(), error=error, ok=ok, form=request.form)

@bp.route("/profile")
def profile():
    return page("profile.html")
