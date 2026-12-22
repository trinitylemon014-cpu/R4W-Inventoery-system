"""Text-only group and one-to-one chat. Stored in the temporary JSON store."""
import json, re
from flask import request, session, abort, jsonify, current_app
from . import store, push
from .ui import bp, page

def current():
    u = store.get_user(session.get("uid"))
    if not u or u["status"] != "active":
        abort(403)
    return u

def contacts(me):
    return sorted((u for u in store.list_users() if u["status"] == "active" and u["id"] != me["id"]),
                  key=lambda u: u["name"].lower())

def conv_key(me, peer):
    if peer == "all":
        return "all"
    if peer not in {u["id"] for u in contacts(me)}:
        abort(404)
    return "~".join(sorted((me["id"], peer)))

def peer_of(me, conv):
    """The chat id as this user sees it, or None if the chat is not theirs."""
    if conv == "all":
        return "all"
    ids = conv.split("~")
    return next(i for i in ids if i != me["id"]) if me["id"] in ids else None

AVATAR_COLORS = ["#2f5bd8", "#15803d", "#6d28d9", "#b45309", "#0f766e", "#c62828", "#5b2a9e", "#9a3412"]

@bp.app_template_filter("initials")
def initials(name):
    """'Grace Wanjiru' -> 'GW', 'Mary' -> 'M' (first letter of the first and last word)."""
    words = [w for w in re.split(r"\s+", (name or "").strip()) if w]
    pick = lambda w: next((c for c in w if c.isalnum()), "")
    letters = pick(words[0]) + (pick(words[-1]) if len(words) > 1 else "") if words else ""
    return letters.upper() or "?"

@bp.app_template_filter("avatar_color")
def avatar_color(uid):
    """The same person always gets the same colour."""
    return AVATAR_COLORS[sum(map(ord, str(uid or ""))) % len(AVATAR_COLORS)]

def quote_of(m, by_id, me_id):
    """What a reply shows about the message it answers. Looked up fresh each time, so if the
    original is later deleted for everyone, its words are gone from the quote too."""
    rid = m.get("reply_to")
    if not rid:
        return None
    r = by_id.get(rid)
    if not r or r["conv"] != m["conv"]:
        return {"id": rid, "missing": True}
    gone = bool(r.get("deleted"))
    return {"id": rid, "mine": r["from"] == me_id, "name": r["name"],
            "text": "" if gone else r["text"][:120], "deleted": gone}

@bp.route("/chat")
def chat():
    me = current()
    peer = request.args.get("with", "")
    people = contacts(me)
    if peer:
        conv_key(me, peer)
    title = "Everyone" if peer == "all" else next((u["name"] for u in people if u["id"] == peer), "")
    return page("chat.html", people=people, peer=peer, title=title)

@bp.route("/chat/send", methods=["POST"])
def chat_send():
    me = current()
    conv = conv_key(me, request.form.get("with", ""))
    text = request.form.get("text", "").strip()[:1000]
    rid = request.form.get("reply_to", type=int)
    if text:
        with store._lock:
            data = store._load()
            data["seq"] = data.get("seq", 0) + 1
            msgs = data.setdefault("messages", [])
            entry = {"id": data["seq"], "conv": conv, "from": me["id"], "name": me["name"],
                     "text": text, "time": store._now()}
            # A reply can only quote a message from this same chat that has not been deleted for everyone.
            if rid and any(x["id"] == rid and x["conv"] == conv and not x.get("deleted") for x in msgs):
                entry["reply_to"] = rid
            msgs.append(entry)
            del msgs[:-3000]          # keep the newest 3000
            store._save(data)
        push.send(me, conv, text)
    return jsonify(ok=True)

@bp.route("/chat/poll")
def chat_poll():
    me = current()
    peer, after = request.args.get("with", ""), request.args.get("after", 0, type=int)
    conv = conv_key(me, peer) if peer else None
    with store._lock:
        data = store._load()
        msgs = [m for m in data.get("messages", []) if me["id"] not in m.get("hidden", [])]
        hidden = [m["id"] for m in data.get("messages", []) if m["conv"] == conv and me["id"] in m.get("hidden", [])]
        read = data.setdefault("read", {}).setdefault(me["id"], {})
        shown = [m for m in msgs if m["conv"] == conv]
        by_id = {m["id"]: m for m in data.get("messages", [])}
        if shown and request.args.get("seen") == "1" and read.get(conv, 0) < shown[-1]["id"]:
            read[conv] = shown[-1]["id"]
            store._save(data)
    unread, incoming = {}, []
    for m in msgs:
        p = peer_of(me, m["conv"])
        if p and not m.get("deleted") and m["from"] != me["id"] and m["id"] > read.get(m["conv"], 0):
            unread[p] = unread.get(p, 0) + 1
            incoming.append({"id": m["id"], "peer": p, "name": m["name"], "text": m["text"]})
    new = [{"id": m["id"], "mine": m["from"] == me["id"], "name": m["name"], "text": m["text"], "time": m["time"],
            "deleted": m.get("deleted", False), "reply": quote_of(m, by_id, me["id"])}
           for m in shown if m["id"] > after]
    return jsonify(messages=new[-200:], unread=unread, incoming=incoming[-5:], hidden=hidden,
                   deleted=[m["id"] for m in shown if m.get("deleted")])

@bp.route("/chat/delete", methods=["POST"])
def chat_delete():
    me = current()
    conv = conv_key(me, request.form.get("with", ""))
    mid, scope = request.form.get("id", type=int), request.form.get("scope")
    with store._lock:
        data = store._load()
        m = next((x for x in data.get("messages", []) if x["id"] == mid and x["conv"] == conv), None)
        if not m or scope not in ("me", "everyone"):
            abort(404)
        if scope == "everyone":
            if m["from"] != me["id"]:       # only the sender can remove it for others
                abort(403)
            m["deleted"], m["text"] = True, ""      # the words are erased from storage
        elif me["id"] not in m.setdefault("hidden", []):
            m["hidden"].append(me["id"])
        store._save(data)
    return jsonify(ok=True)

@bp.app_context_processor
def push_context():
    return {"push_key": lambda: push.keys()["public"]}

@bp.route("/chat/subscribe", methods=["POST"])
def chat_subscribe():
    me = current()
    try:
        sub = json.loads(request.form.get("sub", ""))
        ok = push.subscribe(me["id"], sub)
    except (ValueError, AttributeError):
        ok = False
    if not ok:
        abort(400)
    session["push"] = sub["endpoint"]
    return jsonify(ok=True)

@bp.route("/sw.js")
def chat_sw():
    return current_app.send_static_file("js/sw.js")
