# VidGrab: setup

Files: main.py (FastAPI + yt-dlp), index.html (frontend), requirements.txt, Dockerfile

## Run locally
1. Install Python 3.10+ and ffmpeg (needed for HD merge and MP3).
2. `pip install -r requirements.txt`
3. `uvicorn main:app --reload`
4. Open http://localhost:8000

## Deploy on Render (easiest)
1. Push this folder to a GitHub repo.
2. Render > New > Web Service > pick repo > Runtime: Docker.
3. Deploy. Your site is live on the onrender.com URL; add your own domain in Settings.
(Railway works the same way: New Project > Deploy from GitHub.)

## Deploy on a VPS (Ubuntu)
1. `sudo apt install python3-venv ffmpeg nginx`
2. Upload folder, then `python3 -m venv venv && . venv/bin/activate && pip install -r requirements.txt`
3. Run: `uvicorn main:app --host 127.0.0.1 --port 8000` (use systemd to keep it alive)
4. Nginx: proxy_pass http://127.0.0.1:8000; add `proxy_read_timeout 300;` then enable HTTPS with certbot.

## Settings (environment variables)
ALLOWED_ORIGINS, RATE_LIMIT_PER_MIN (10), MAX_CONCURRENT (2), MAX_DURATION_MIN (60), MAX_FILE_MB (300)

## Keep it working
Sites change often. Update yt-dlp regularly: `pip install -U yt-dlp` and redeploy.
Instagram/Facebook/YouTube sometimes block datacenter IPs; if so you may need cookies or a proxy.
Edit the Privacy/Terms/DMCA text in index.html and put in your real contact email.
