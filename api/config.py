"""Carousel Forge — Configuration."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load env from ~/.hermes/.env (PM2 doesn't auto-load .env files)
_env_path = Path.home() / ".hermes" / ".env"
if _env_path.exists():
    for _line in _env_path.read_text().splitlines():
        if "=" in _line and not _line.startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

# API settings
API_PORT = 8040
API_KEY = os.environ.get("CAROUSEL_FORGE_API_KEY", "cf-dev-fallback-key-change-me")

# CORS
CORS_ORIGINS = [
    "https://sosmed-web.pages.dev",
    "https://sosmed.wuz.web.id",
    "http://localhost:5173",
]

# Friday Remote
# ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
# (uncomment + set BROWSER_IMAGE_ENABLED=false + pm2 restart to roll back)
# FRIDAY_REMOTE_URL = os.environ.get("FRIDAY_REMOTE_URL", "https://ws-friday.wuz.web.id")
# FRIDAY_EXT_ID = os.environ.get("FRIDAY_EXT_ID", "mjaapemffpalnidildnkdnnanpghfpgp")
# FRIDAY_REMOTE_API_KEY = os.environ.get("FRIDAY_API_KEY", "")
# ── end friday remote ──

# Provider URLs
PROVIDER_URLS = {
    "gemini": "https://gemini.google.com/app",
    "chatgpt": "https://chatgpt.com/g/g-p-69ea338dec908191b9b5b6426cc1975f-imgayomain/project",
}

# Poll settings
IMAGE_POLL_INTERVAL = 5       # seconds between getImageData checks
IMAGE_MAX_WAIT = 120           # max seconds to wait for image generation
SLIDE_COOLDOWN = 15            # seconds between slides
MAX_SLIDE_RETRIES = 2          # retry per slide on failure

# Worker
POLL_INTERVAL = 10             # seconds between DB polls
