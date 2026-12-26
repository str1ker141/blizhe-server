from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import json
import os
import base64
import asyncio
import requests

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

OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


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


# ===== ПРОФИЛЬ =====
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
        "pair": users.get(user_id, {}).get("pair", {}),
        "photos": users.get(user_id, {}).get("photos", []),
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


# ===== АНКЕТА ПАРЫ =====
@app.route("/api/pair/<user_id>", methods=["GET", "POST"])
def pair(user_id):
    users = load_users()
    user = users.get(str(user_id))
    if not user:
        return jsonify({"ok": False, "error": "not_found"}), 404

    if request.method == "GET":
        return jsonify({"ok": True, "pair": user.get("pair", {})})

    data = request.get_json() or {}
    user["pair"] = {
        "duration": (data.get("duration") or "").strip(),
        "movies": (data.get("movies") or "").strip(),
        "games": (data.get("games") or "").strip(),
    }
    users[str(user_id)] = user
    save_users(users)
    return jsonify({"ok": True, "pair": user["pair"]})


# ===== ФОТО =====
@app.route("/api/photos/<user_id>", methods=["GET", "POST"])
def photos(user_id):
    users = load_users()
    user = users.get(str(user_id))
    if not user:
        return jsonify({"ok": False, "error": "not_found"}), 404

    if request.method == "GET":
        return jsonify({"ok": True, "photos": user.get("photos", [])})

    data = request.get_json() or {}
    photos_list = data.get("photos") or []
    if not isinstance(photos_list, list):
        return jsonify({"ok": False, "error": "bad_request"}), 400

    user["photos"] = photos_list
    users[str(user_id)] = user
    save_users(users)
    return jsonify({"ok": True})


# ===== ARGUS (поиск в интернете) =====
def argus_search(query, max_results=5):
    async def _search():
        from argus.broker.router import create_broker
        from argus.models import SearchQuery, SearchMode
        broker = create_broker()
        response = await broker.search(
            SearchQuery(query=query, mode=SearchMode.DISCOVERY, max_results=max_results)
        )
        results = []
        for r in response.results:
            results.append({
                "title": getattr(r, "title", ""),
                "url": getattr(r, "url", ""),
                "snippet": getattr(r, "snippet", ""),
            })
        return results

    try:
        return asyncio.run(_search())
    except Exception as e:
        return [{"error": str(e)}]


# ===== ИИ-АГЕНТ (Argus + OpenRouter) =====
@app.route("/api/agent", methods=["POST"])
def agent():
    data = request.get_json() or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"ok": False, "error": "empty"}), 400

    if not OPENROUTER_KEY:
        return jsonify({"ok": False, "error": "no_api_key"}), 500

    lower = message.lower().strip()
    search_context = ""

    search_queries = {
        "/movies": "лучшие фильмы для пар смотреть вместе с оценкой IMDb",
        "/games": "лучшие игры для пар играть вместе",
        "/questions": "вопросы для сближения пар отношения",
        "/date": "идеи для свидания пар",
        "фильмы": "лучшие фильмы для пар смотреть вместе с оценкой IMDb",
        "игры": "лучшие игры для пар играть вместе",
        "вопросы": "вопросы для сближения пар отношения",
        "свидание": "идеи для свидания пар",
    }

    if lower in search_queries:
        results = argus_search(search_queries[lower], max_results=5)
        if results and "error" not in results[0]:
            search_context = "\n\nВот что нашлось в интернете:\n" + "\n".join(
                f"- {r['title']}: {r['snippet']} ({r['url']})"
                for r in results
            )

    system_prompt = (
        "Ты — любовный куратор, но специализируешься именно на ИНТЕРНЕТ-ОТНОШЕНИЯХ: "
        "переписки, онлайн-знакомства, видеозвонки, сближение на расстоянии, "
        "как поддерживать связь в сети, как перейти от переписки к встрече. "
        "Ты не даёшь советов по бытовым или офлайн-отношениям, если это не связано с онлайн-общением. "
        "Отвечай кратко и по делу: максимум 4–6 предложений, без вступлений, без воды. "
        "Если пользователь просит список фильмов — дай 6–7 пунктов НУМЕРОВАННЫМ списком (1., 2., 3. ...), "
        "и для каждого фильма укажи название, год и оценку IMDb со звёздочкой (например: ⭐ 8.5). "
        "Если просит игры — 6–7 пунктов, без оценок. "
        "Пиши только суть."
    )

    user_message = message + search_context

    try:
        resp = requests.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {OPENROUTER_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://blizhe-server.onrender.com",
                "X-OpenRouter-Title": "Blizhe",
            },
            json={
                "model": "openrouter/free",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            },
            timeout=60,
        )
        result = resp.json()
        reply = result["choices"][0]["message"]["content"]
        return jsonify({"ok": True, "reply": reply})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/avatars/<path:filename>")
def serve_avatar(filename):
    return send_from_directory(AVATAR_DIR, filename)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
    
