"""
Web Chat Server — with File Sharing
=====================================
Install: pip install flask flask-socketio pymongo python-dotenv
Run:     python server.py
"""

import os
import base64
from datetime import datetime
from flask import Flask, render_template, request, send_from_directory
from flask_socketio import SocketIO, emit
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "chatapp_secret_2024")
socketio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=50 * 1024 * 1024)  # 50MB

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ── MongoDB ───────────────────────────────────
MONGO_URI    = os.getenv("MONGO_URI", "mongodb://localhost:27017")
db           = None
messages_col = None
users_col    = None

try:
    from pymongo import MongoClient
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    client.server_info()
    db           = client["chatapp"]
    messages_col = db["messages"]
    users_col    = db["users"]
    print(f"[DB] MongoDB connected: {MONGO_URI}")
except Exception as e:
    print(f"[DB] MongoDB not available — running without DB ({e})")

online   = {}   # { username: sid }
mem_users = {}  # fallback { email: {username, email} }


def ts():
    return datetime.now().strftime("%H:%M")


# ── User helpers ──────────────────────────────
def find_by_email(email):
    if users_col is not None:
        return users_col.find_one({"email": email})
    return mem_users.get(email)


def create_or_update_user(username, email):
    if users_col is not None:
        users_col.update_one(
            {"email": email},
            {"$set": {"username": username, "email": email}},
            upsert=True
        )
    else:
        mem_users[email] = {"username": username, "email": email}


# ── Message helpers ───────────────────────────
def save_msg(type_, sender, recipients, text=None, file_url=None, file_name=None, file_type=None, gid=None):
    if messages_col is None:
        return
    try:
        messages_col.insert_one({
            "type":      type_,
            "from":      sender,
            "to":        recipients,
            "text":      text,
            "file_url":  file_url,
            "file_name": file_name,
            "file_type": file_type,
            "gid":       gid,
            "timestamp": datetime.utcnow(),
            "time_str":  ts()
        })
    except Exception as e:
        print(f"[DB] save error: {e}")


def get_history(type_, participants=None, gid=None, limit=50):
    if messages_col is None:
        return []
    try:
        if type_ == "private":
            query = {
                "type": "private",
                "$or": [
                    {"from": participants[0], "to": participants[1]},
                    {"from": participants[1], "to": participants[0]}
                ]
            }
        elif type_ == "group":
            query = {"type": "group", "gid": gid}
        else:
            query = {"type": "broadcast"}

        docs = messages_col.find(query).sort("timestamp", 1).limit(limit)
        return [{
            "from":      d["from"],
            "text":      d.get("text"),
            "file_url":  d.get("file_url"),
            "file_name": d.get("file_name"),
            "file_type": d.get("file_type"),
            "time":      d["time_str"]
        } for d in docs]
    except Exception as e:
        print(f"[DB] history error: {e}")
        return []


def push_user_list():
    socketio.emit("user_list", {"users": list(online.keys())})


def build_payload(sender, text=None, file_url=None, file_name=None, file_type=None, **extra):
    p = {"from": sender, "time": ts()}
    if text:      p["text"]      = text
    if file_url:  p["file_url"]  = file_url
    if file_name: p["file_name"] = file_name
    if file_type: p["file_type"] = file_type
    p.update(extra)
    return p


# ── Routes ────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# ── Socket Events ─────────────────────────────
@socketio.on("connect")
def on_connect():
    print(f"[CONNECT] {request.sid}")


@socketio.on("join")
def on_join(data):
    username = data.get("username", "").strip()
    email    = data.get("email", "").strip().lower()

    if not username or not email:
        emit("error", {"text": "Username and email are required."})
        return

    existing = find_by_email(email)
    if existing:
        old_username = existing["username"]
        old_sid = online.get(old_username)
        if old_sid and old_sid != request.sid:
            socketio.emit("kicked", {}, to=old_sid)
            online.pop(old_username, None)
        if old_username != username:
            create_or_update_user(username, email)
    else:
        create_or_update_user(username, email)

    online[username] = request.sid
    print(f"[JOIN] {username} ({email})")
    emit("joined", {"username": username})
    push_user_list()
    socketio.emit("system_msg", {"text": f"{username} joined.", "time": ts()})


@socketio.on("disconnect")
def on_disconnect():
    username = next((u for u, sid in online.items() if sid == request.sid), None)
    if username:
        online.pop(username)
        push_user_list()
        socketio.emit("system_msg", {"text": f"{username} left.", "time": ts()})
        print(f"[LEFT] {username}")


@socketio.on("get_history")
def on_get_history(data):
    me    = next((u for u, sid in online.items() if sid == request.sid), None)
    type_ = data.get("type")
    gid   = data.get("gid")
    with_ = data.get("with")

    if type_ == "private":
        history = get_history("private", [me, with_])
    elif type_ == "group":
        history = get_history("group", gid=gid)
    else:
        history = get_history("broadcast")

    emit("history", {"type": type_, "gid": gid, "with": with_, "messages": history})


# ── File upload ───────────────────────────────
@socketio.on("upload_file")
def on_upload_file(data):
    sender    = next((u for u, sid in online.items() if sid == request.sid), None)
    file_data = data.get("file_data")   # base64 string
    file_name = data.get("file_name")
    file_type = data.get("file_type")   # mime type
    chat_type = data.get("chat_type")   # private / group / broadcast
    to        = data.get("to")
    gid       = data.get("gid")
    members   = data.get("members", [])

    if not file_data or not file_name:
        emit("error", {"text": "Invalid file upload."})
        return

    # save file to disk
    try:
        ext       = os.path.splitext(file_name)[1]
        safe_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}_{sender}{ext}"
        file_path = os.path.join(UPLOAD_FOLDER, safe_name)
        with open(file_path, "wb") as f:
            f.write(base64.b64decode(file_data))
        file_url = f"/uploads/{safe_name}"
        print(f"[FILE] {sender} uploaded {file_name} ({file_type})")
    except Exception as e:
        emit("error", {"text": f"File save failed: {e}"})
        return

    payload = build_payload(sender, file_url=file_url, file_name=file_name, file_type=file_type)

    if chat_type == "private":
        payload["to"] = to
        save_msg("private", sender, to, file_url=file_url, file_name=file_name, file_type=file_type)
        target = online.get(to)
        if target:
            emit("private", payload, to=target)
        emit("private", payload, to=request.sid)

    elif chat_type == "group":
        payload["gid"]     = gid
        payload["members"] = members
        save_msg("group", sender, members, file_url=file_url, file_name=file_name, file_type=file_type, gid=gid)
        for m in members:
            sid = online.get(m)
            if sid:
                emit("group", payload, to=sid)
        emit("group", payload, to=request.sid)

    elif chat_type == "broadcast":
        save_msg("broadcast", sender, list(online.keys()), file_url=file_url, file_name=file_name, file_type=file_type)
        socketio.emit("broadcast_msg", payload)


# ── Text messages ─────────────────────────────
@socketio.on("private")
def on_private(data):
    sender = next((u for u, sid in online.items() if sid == request.sid), None)
    to, text, time = data["to"], data["text"], ts()
    save_msg("private", sender, to, text=text)
    payload = {"from": sender, "to": to, "text": text, "time": time}
    target  = online.get(to)
    if target:
        emit("private", payload, to=target)
    emit("private", payload, to=request.sid)


@socketio.on("group")
def on_group(data):
    sender  = next((u for u, sid in online.items() if sid == request.sid), None)
    members, gid, text, time = data["members"], data["gid"], data["text"], ts()
    save_msg("group", sender, members, text=text, gid=gid)
    payload = {"from": sender, "gid": gid, "members": members, "text": text, "time": time}
    for m in members:
        sid = online.get(m)
        if sid:
            emit("group", payload, to=sid)
    emit("group", payload, to=request.sid)


@socketio.on("broadcast_msg")
def on_broadcast(data):
    sender = next((u for u, sid in online.items() if sid == request.sid), None)
    text, time = data["text"], ts()
    save_msg("broadcast", sender, list(online.keys()), text=text)
    socketio.emit("broadcast_msg", {"from": sender, "text": text, "time": time})


@socketio.on("typing")
def on_typing(data):
    sender    = next((u for u, sid in online.items() if sid == request.sid), None)
    to        = data.get("to")
    gid       = data.get("gid")
    is_typing = data.get("typing", False)
    if to:
        sid = online.get(to)
        if sid:
            emit("typing", {"from": sender, "to": to, "typing": is_typing}, to=sid)
    elif gid:
        for m in gid.split(","):
            if m != sender:
                sid = online.get(m)
                if sid:
                    emit("typing", {"from": sender, "gid": gid, "typing": is_typing}, to=sid)


if __name__ == "__main__":
    import socket as _socket
    try:
        local_ip = _socket.gethostbyname(_socket.gethostname())
    except:
        local_ip = "127.0.0.1"

    print("=" * 50)
    print("  Web Chat Server (with File Sharing)")
    print(f"  Local:   http://localhost:5000")
    print(f"  Network: http://{local_ip}:5000")
    print(f"  Max file size: 50MB")
    print("=" * 50)
    socketio.run(app, host="0.0.0.0", port=5000, debug=False, allow_unsafe_werkzeug=True)