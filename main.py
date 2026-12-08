import os
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
TELEGRAM_WEBAPP_URL = os.getenv("TELEGRAM_WEBAPP_URL", "")
JAMENDO_CLIENT_ID = os.getenv("JAMENDO_CLIENT_ID", "")

app = FastAPI(title="Telegram Music MVP")
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def home():
    with open("static/index.html", encoding="utf-8") as f:
        return f.read()


@app.get("/health")
async def health():
    return {"ok": True}


def normalize_tracks(items):
    results = []
    for track in items:
        licenses = track.get("licenses") or []
        results.append({
            "id": str(track.get("id", "")),
            "name": track.get("name") or "Unknown track",
            "artist": track.get("artist_name") or "Unknown artist",
            "album": track.get("album_name") or "",
            "image": track.get("album_image") or track.get("image") or "",
            "audio": track.get("audio") or "",
            "duration": track.get("duration") or 0,
            "license": licenses,
            "source": "Jamendo",
            "source_url": track.get("shareurl") or "",
        })
    return results


@app.get("/api/catalog")
async def catalog(section: str = "popular", genre: str = "", offset: int = 0):
    if not JAMENDO_CLIENT_ID:
        raise HTTPException(503, "Music catalog is not configured yet")

    genres = {
        "hiphop": "hiphop", "trap": "hiphop", "electronic": "electronic",
        "ambient": "ambient", "indie": "indie", "rnb": "rnb",
        "rock": "rock", "pop": "pop", "jazz": "jazz",
        "chillout": "chillout", "metal": "metal", "house": "house",
    }
    params = {
        "client_id": JAMENDO_CLIENT_ID,
        "format": "json",
        "limit": 20,
        "offset": max(0, min(offset, 500)),
        "include": "licenses",
        "audioformat": "mp32",
        "type": "single albumtrack",
    }

    if section == "new":
        params["order"] = "releasedate_desc"
    elif section == "featured":
        params.update({"featured": "1", "tags": "pop", "groupby": "artist_id",
                       "boost": "popularity_month"})
    elif section == "genre":
        tag = genres.get(genre.lower())
        if not tag:
            raise HTTPException(400, "Unsupported genre")
        params.update({"fuzzytags": tag, "boost": "popularity_month"})
    else:
        params["order"] = "popularity_month"

    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get("https://api.jamendo.com/v3.0/tracks/", params=params)
        response.raise_for_status()
        payload = response.json()

    return {"results": normalize_tracks(payload.get("results", [])),
            "section": section, "genre": genre, "offset": params["offset"]}


@app.get("/api/search")

async def search_tracks(q: str):
    if not JAMENDO_CLIENT_ID:
        raise HTTPException(503, "Music catalog is not configured yet")
    q = q.strip()
    if len(q) < 2:
        return {"results": []}

    params = {
        "client_id": JAMENDO_CLIENT_ID,
        "format": "json",
        "limit": 20,
        "search": q,
        "include": "licenses",
        "audioformat": "mp32",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get("https://api.jamendo.com/v3.0/tracks/", params=params)
        response.raise_for_status()
        payload = response.json()

    results = normalize_tracks(payload.get("results", []))\n    return {"results": results}


async def telegram_call(method: str, payload: dict):
    if not BOT_TOKEN:
        raise HTTPException(503, "BOT_TOKEN is not configured")
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise HTTPException(502, f"Telegram API error: {data}")
        return data


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    if TELEGRAM_WEBHOOK_SECRET:
        received = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if received != TELEGRAM_WEBHOOK_SECRET:
            raise HTTPException(403, "Invalid webhook secret")

    update = await request.json()
    message = update.get("message") or update.get("edited_message")
    if not message:
        return {"ok": True}

    chat_id = message.get("chat", {}).get("id")
    text = (message.get("text") or "").strip()
    if not chat_id:
        return {"ok": True}

    if text.startswith("/start"):
        keyboard = None
        if TELEGRAM_WEBAPP_URL:
            keyboard = {
                "keyboard": [[{
                    "text": "🎧 Открыть музыку",
                    "web_app": {"url": TELEGRAM_WEBAPP_URL}
                }]],
                "resize_keyboard": True,
                "is_persistent": True
            }
        await telegram_call("sendMessage", {
            "chat_id": chat_id,
            "text": "Добро пожаловать! Нажми кнопку ниже, чтобы открыть музыкальный сервис.",
            **({"reply_markup": keyboard} if keyboard else {})
        })
    else:
        await telegram_call("sendMessage", {
            "chat_id": chat_id,
            "text": "Чтобы открыть музыкальный сервис, отправь /start."
        })

    return {"ok": True}
