from flask import Blueprint, render_template, redirect, url_for, request, session
from . import preview_data as d

bp = Blueprint("ui", __name__)

ADMIN_NAV = [("dashboard", "Dashboard", "speedometer2"), ("inventory", "Inventory", "box-seam"),
             ("receiving", "Receiving", "truck"), ("issuing", "Issuing", "send"),
             ("returns", "Returns", "arrow-return-left"), ("damage", "Damage Reports", "exclamation-triangle"),
             ("adjustments", "Adjustments", "sliders"), ("reports", "Reports", "bar-chart-line"),
             ("users", "Users", "people"), ("audit", "Audit Logs", "journal-text"),
             ("settings", "Settings", "gear")]
WORKER_NAV = [("worker_dashboard", "Dashboard", "speedometer2"), ("worker_requests", "My Requests", "clipboard-check"),
              ("inventory", "Browse Items", "box-seam"), ("returns", "Return Items", "arrow-return-left"),
              ("damage", "Report Damage", "exclamation-triangle"), ("profile", "Profile", "person")]

@bp.app_context_processor
def shell():
    role = session.get("role", "admin")
    return {"role": role, "nav": WORKER_NAV if role == "worker" else ADMIN_NAV,
            "preview": d.PREVIEW, "endpoint": request.endpoint.split(".")[-1] if request.endpoint else ""}

def page(tpl, **kw):
    return render_template(tpl, **kw)

@bp.route("/")
def home():
    return redirect(url_for("ui.login"))

@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        # Authentication is wired in the backend phase; this routes by role for UI review.
        session["role"] = "worker" if request.form.get("username", "").startswith("w") else "admin"
        return redirect(url_for("ui.worker_dashboard" if session["role"] == "worker" else "ui.dashboard"))
    return page("login.html")

@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("ui.login"))

@bp.route("/switch/<role>")
def switch(role):
    session["role"] = "worker" if role == "worker" else "admin"
    return redirect(url_for("ui.worker_dashboard" if role == "worker" else "ui.dashboard"))

@bp.route("/dashboard")
def dashboard():
    return page("dashboard.html", s=d.stats(), mv=d.movement(), dist=d.distribution())

@bp.route("/worker")
def worker_dashboard():
    return page("worker_dashboard.html", s=d.worker_stats(), activity=d.activity())

@bp.route("/inventory")
def inventory():
    return page("inventory.html", items=d.items())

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

@bp.route("/users")
def users():
    return page("users.html", rows=d.users())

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
