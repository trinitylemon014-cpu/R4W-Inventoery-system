"""Web push: pop-ups that reach a device even when the app is closed."""
import base64, json, logging, os, re, threading
from urllib.parse import urlparse
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import webpush, WebPushException
from . import store

log = logging.getLogger("gunicorn.error")   # shows up in the Render log

HOSTS = r"(fcm\.googleapis\.com|([a-z0-9-]+\.)*(push\.services\.mozilla\.com|notify\.windows\.com|push\.apple\.com))"

def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

def keys():
    with store._lock:
        data = store._load()
        if "vapid" not in data:
            k = ec.generate_private_key(ec.SECP256R1())
            data["vapid"] = {
                "private": b64(k.private_bytes(s.Encoding.DER, s.PrivateFormat.PKCS8, s.NoEncryption())),
                "public": b64(k.public_key().public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint))}
            store._save(data)
        return data["vapid"]

def subscribe(uid, sub):
    u = urlparse(sub.get("endpoint", ""))
    if u.scheme != "https" or not re.fullmatch(HOSTS, u.hostname or "") or not sub.get("keys"):
        return False
    with store._lock:
        data = store._load()
        data.setdefault("subs", {})[sub["endpoint"]] = {"uid": uid, "sub": sub}
        store._save(data)
    return True

def unsubscribe(endpoint):
    with store._lock:
        data = store._load()
        if data.get("subs", {}).pop(endpoint, None):
            store._save(data)

def _send(targets, key):
    subject = os.environ.get("RENDER_EXTERNAL_URL") or "mailto:admin@example.com"
    for sub, payload in targets:
        try:
            webpush(sub, json.dumps(payload), vapid_private_key=key, vapid_claims={"sub": subject},
                    ttl=3 * 86400, headers={"Urgency": "high"}, timeout=10)
            log.info("push: accepted by %s", urlparse(sub["endpoint"]).hostname)
        except WebPushException as e:
            log.warning("push: rejected by %s: %s", urlparse(sub["endpoint"]).hostname,
                        e.response.status_code if e.response is not None else e)
            if e.response is not None and e.response.status_code in (404, 410):
                unsubscribe(sub["endpoint"])          # the device dropped this subscription
        except Exception as e:                        # one bad device must not stop the others
            log.warning("push: could not send: %s", e)

def send(sender, conv, text):
    data = store._load()
    active = {u["id"] for u in data["users"] if u["status"] == "active"}
    members = active if conv == "all" else active & set(conv.split("~"))
    title = sender["name"] + (" (Everyone)" if conv == "all" else "")
    peer = "all" if conv == "all" else sender["id"]
    targets = [(x["sub"], {"title": title, "body": text[:200], "url": "/chat?with=" + peer})
               for x in data.get("subs", {}).values() if x["uid"] in members - {sender["id"]}]
    log.info("push: message goes to %d device(s)", len(targets))
    t = threading.Thread(target=_send, args=(targets, keys()["private"]), daemon=True)
    t.start()
    return t
