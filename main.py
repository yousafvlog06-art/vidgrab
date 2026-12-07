import ipaddress, os, shutil, socket, tempfile, threading, time
from collections import defaultdict, deque
from urllib.parse import urlparse

import yt_dlp
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

BASE = os.path.dirname(os.path.abspath(__file__))
ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
MAX_MIN = int(os.getenv("MAX_DURATION_MIN", "60"))
MAX_MB = int(os.getenv("MAX_FILE_MB", "300"))
RATE = int(os.getenv("RATE_LIMIT_PER_MIN", "10"))
slots = threading.BoundedSemaphore(int(os.getenv("MAX_CONCURRENT", "2")))

app = FastAPI(title="VidGrab")
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])

hits = defaultdict(deque)


def limit(req: Request):
    ip = req.headers.get("x-forwarded-for", req.client.host).split(",")[0].strip()
    now, q = time.time(), hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE:
        raise HTTPException(429, "rate_limited")
    q.append(now)


def check_url(url: str) -> str:
    url = (url or "").strip()
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(400, "invalid_url")
    try:
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise HTTPException(400, "invalid_url")
    except socket.gaierror:
        raise HTTPException(400, "invalid_url")
    return url


def classify(msg: str) -> str:
    m = msg.lower()
    if "unsupported url" in m:
        return "unsupported"
    if any(k in m for k in ("private", "login", "sign in", "members", "age")):
        return "private_video"
    return "failed"


class UrlIn(BaseModel):
    url: str


@app.post("/api/info")
def info(body: UrlIn, request: Request):
    limit(request)
    url = check_url(body.url)
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 15}) as y:
            d = y.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise HTTPException(400, classify(str(e)))
    if d.get("entries"):
        d = next(iter(d["entries"]))
    heights = sorted({f["height"] for f in d.get("formats", []) if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    picks = [h for h in heights if h in (2160, 1440, 1080, 720, 480, 360)][:3] or heights[:1]
    options = [{"q": str(h), "label": "HD" if h >= 720 else "SD", "height": h} for h in picks]
    if not options:
        options = [{"q": "best", "label": "HD", "height": None}]
    options.append({"q": "audio", "label": "MP3", "height": None})
    return {
        "title": d.get("title") or "Video",
        "thumbnail": d.get("thumbnail"),
        "duration": d.get("duration"),
        "uploader": d.get("uploader"),
        "options": options,
    }


@app.get("/api/download")
def download(request: Request, url: str, q: str = "best"):
    limit(request)
    url = check_url(url)
    if q not in ("best", "audio") and not q.isdigit():
        raise HTTPException(400, "invalid_url")
    if not slots.acquire(blocking=False):
        raise HTTPException(503, "busy")
    tmp = tempfile.mkdtemp()

    def cleanup():
        shutil.rmtree(tmp, ignore_errors=True)
        slots.release()

    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20,
        "outtmpl": os.path.join(tmp, "%(title).80B.%(ext)s"),
        "max_filesize": MAX_MB * 1024 * 1024,
        "match_filter": yt_dlp.utils.match_filter_func(f"duration <? {MAX_MIN * 60}"),
        "merge_output_format": "mp4",
    }
    if q == "audio":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    elif q == "best":
        opts["format"] = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"
    else:
        h = int(q)
        opts["format"] = (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}][ext=mp4]/"
                          f"bv*[height<={h}]+ba/b[height<={h}]/b")
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            y.extract_info(url, download=True)
        files = os.listdir(tmp)
        if not files:
            raise HTTPException(400, "too_large_or_long")
        return FileResponse(os.path.join(tmp, files[0]), filename=files[0], background=BackgroundTask(cleanup))
    except HTTPException:
        cleanup()
        raise
    except yt_dlp.utils.DownloadError as e:
        cleanup()
        raise HTTPException(400, classify(str(e)))
    except Exception:
        cleanup()
        raise HTTPException(500, "failed")


@app.get("/")
def home():
    return FileResponse(os.path.join(BASE, "index.html"))


@app.get("/manifest.json")
def manifest():
    return FileResponse(os.path.join(BASE, "manifest.json"), media_type="application/manifest+json")


@app.get("/icon.svg")
def icon():
    return FileResponse(os.path.join(BASE, "icon.svg"), media_type="image/svg+xml")


@app.get("/sw.js")
def sw():
    return FileResponse(os.path.join(BASE, "sw.js"), media_type="application/javascript")
