from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import json
import os
import base64

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    return response


USERS_FILE = "users.json"
AVATAR_DIR = "avatars"


def load_users():
    if not os.path.exists(USERS_FILE):
        return {}
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_users(users):
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)


@app.route("/api/check-username", methods=["POST"])
def check_username():
    data = request.get_json() or {}
    username = (data.get("username") or "").strip().lower()
    if not username:
        return jsonify({"free": False, "error": "empty"}), 400
    users = load_users()
    taken = any(u.get("username") == username for u in users.values())
    return jsonify({"free": not taken})


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "")
    username = (data.get("username") or "").strip().lower()
    bot_nick = (data.get("botNick") or "").strip().replace("@", "")
    bio = (data.get("bio") or "").strip()[:160]
    avatar = data.get("avatar")

    if not user_id or not username or not bot_nick:
        return jsonify({"ok": False, "error": "missing_fields"}), 400

    users = load_users()
    for uid, u in users.items():
        if uid != user_id and u.get("username") == username:
            return jsonify({"ok": False, "error": "username_taken"}), 409

    avatar_path = None
    if avatar and avatar.startswith("data:image"):
        os.makedirs(AVATAR_DIR, exist_ok=True)
        header, b64 = avatar.split(",", 1)
        ext = "png"
        if "jpeg" in header or "jpg" in header:
            ext = "jpg"
        elif "webp" in header:
            ext = "webp"
        filename = f"{user_id}.{ext}"
        path = os.path.join(AVATAR_DIR, filename)
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        avatar_path = f"/avatars/{filename}"

    users[user_id] = {
        "username": username,
        "botNick": bot_nick,
        "bio": bio,
        "avatar": avatar_path,
    }
    save_users(users)
    return jsonify({"ok": True, "profile": users[user_id]})


@app.route("/api/profile/<user_id>", methods=["GET"])
def get_profile(user_id):
    users = load_users()
    profile = users.get(str(user_id))
    if not profile:
        return jsonify({"ok": False, "error": "not_found"}), 404
    return jsonify({"ok": True, "profile": profile})


@app.route("/avatars/<path:filename>")
def serve_avatar(filename):
    return send_from_directory(AVATAR_DIR, filename)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
