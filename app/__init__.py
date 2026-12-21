import os
from datetime import timedelta
from flask import Flask
from werkzeug.security import generate_password_hash

def create_app():
    app = Flask(__name__)
    on_render = bool(os.environ.get("RENDER"))
    secret = os.environ.get("SECRET_KEY")
    if on_render and not secret:
        raise RuntimeError("SECRET_KEY is not set. Add it in Render > Environment.")
    app.config.update(SECRET_KEY=secret or "dev-only",
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=on_render,
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
                      MAX_CONTENT_LENGTH=6 * 1024 * 1024)
    from . import store
    from .ui import bp
    app.register_blueprint(bp)

    # First administrator comes from environment variables (never from code or GitHub).
    name = os.environ.get("ADMIN_NAME", "").strip()
    phone = os.environ.get("ADMIN_PHONE", "").strip()
    pw = os.environ.get("ADMIN_PASSWORD", "")
    if name or phone or pw:
        p = store.normalize_phone(phone)
        if not (name and p and len(pw) >= 8):
            app.logger.error("Admin not created: set ADMIN_NAME, a valid ADMIN_PHONE and an ADMIN_PASSWORD of 8+ characters.")
        else:
            store.ensure_admin(name, p, generate_password_hash(pw))
            app.logger.info("Administrator account ready for %s", p[:-4] + "****")
    return app
