# Carousel Forge — Deployment & Ops

---

## Prerequisites

- Python 3.11+
- PostgreSQL 14+
- PM2 (process manager)
- Caddy (reverse proxy)
- Playwright + Chromium (for hybrid_cover HTML rendering)
- boto3, psycopg2, FastAPI, Uvicorn
- `ddgs` package (DuckDuckGo search)

---

## First-Time Setup

### 1. Database

```sql
CREATE DATABASE carousel_forge;

\c carousel_forge

CREATE TABLE jobs (
    id SERIAL PRIMARY KEY,
    topic TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'gemini',
    config JSONB,
    caption TEXT,
    visual_style TEXT,
    color_palette JSONB DEFAULT '[]'::jsonb,
    slide_count INTEGER DEFAULT 5,
    slides JSONB DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    attempt INTEGER DEFAULT 0,
    webhook_url TEXT,
    webhook_sent BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ DEFAULT now(),
    completed_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    template TEXT DEFAULT 'ai_illustrated'
);
```

### 2. Environment Variables

Ensure these exist in `~/.hermes/.env`:

```bash
# API key
CAROUSEL_FORGE_API_KEY=cf-your-secure-key-here

# OpenRouter (LLM + image gen fallback)
OPENROUTER_API_KEY=sk-or-...

# R2 Storage
R2_ENDPOINT=https://<account_id>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID=<key_id>
R2_SECRET_ACCESS_KEY=<secret>
R2_BUCKET_NAME=sosmed
R2_PUBLIC_URL=https://r2-public-url.example.com

# Friday Remote
FRIDAY_REMOTE_URL=https://ws-friday.wuz.web.id
FRIDAY_EXT_ID=mjaapemffpalnidildnkdnnanpghfpgp
```

### 3. Install Playwright (for hybrid_cover)

```bash
# Install Playwright Python package
pip install playwright

# Install Chromium browser
python3 -m playwright install chromium
# Or use existing Chromium:
# export PLAYWRIGHT_BROWSERS_PATH=/openclaw/cache/ms-playwright
```

### 4. Start Processes

```bash
cd /openclaw/hermes/agents/sunday/projects/carousel-forge

pm2 start "uvicorn api.main:app --host 0.0.0.0 --port 8040" \
  --name carousel-forge-api

PYTHONUNBUFFERED=1 pm2 start "python3 worker/carousel_worker.py" \
  --name carousel-forge-worker

pm2 save
```

### 5. Caddy

```caddyfile
handle_path /api/carousel/* {
    reverse_proxy 127.0.0.1:8040
}
```

Reload: `sudo systemctl reload caddy`

---

## Operations

### Check Status

```bash
# PM2
pm2 list

# Health
curl -s -H "X-API-Key: cf-YOUR-KEY" \
  https://sosmed.wuz.web.id/api/carousel/health | jq .

# Queue
psql -U cryptospike -d carousel_forge -c \
  "SELECT status, count(*) FROM jobs GROUP BY status ORDER BY status;"
```

### View Logs

```bash
# API
pm2 logs carousel-forge-api --lines 50

# Worker
pm2 logs carousel-forge-worker --lines 50

# Specific job
pm2 logs carousel-forge-worker --lines 300 | grep "Job #23"
```

### Restart

```bash
pm2 restart carousel-forge-api
pm2 restart carousel-forge-worker
```

---

## Troubleshooting

### Friday Remote Always Fails

Expected behavior. OpenRouter fallback handles image generation.

### hybrid_cover Content Slides Blank

Check Playwright/Chromium:
```bash
# Test render manually
python3 -c "
import sys; sys.path.insert(0, 'api')
from html_renderer import render_content_slide
slide = {'layout': 'stat_highlight', 'title': 'TEST', 'body': 'Hello'}
config = {'color_palette': ['#1a1a2e', '#16213e'], 'visual_style': 'minimalist'}
img = render_content_slide(slide, config)
print(f'{len(img)} bytes') if img else print('FAILED')
"
```

Common issues:
- Chromium not installed: `python3 -m playwright install chromium`
- Fonts not loading (Google Fonts blocked): check network access
- Timeout: increase Playwright timeout in html_renderer.py

### Config Generation Fails (Phase 1-3)

Check OpenRouter API key:
```bash
echo $OPENROUTER_API_KEY | head -c 10
```

The 4-phase pipeline requires OpenRouter DeepSeek-V3. If it fails:
1. Check API key validity
2. Check OpenRouter rate limits
3. Check worker logs for specific phase failure

### Slides Stuck in "pending"

Check if worker is processing:
```bash
psql -U cryptospike -d carousel_forge -c \
  "SELECT id, status, slides_done FROM jobs WHERE status = 'running';"
```

If job is `running` but no progress:
- Worker may have crashed mid-job → restart worker
- Friday Remote may be hanging → check `/health`

### R2 Upload Fails

Same troubleshooting as Image Forge (see Image Forge DEPLOYMENT.md).

---

## Cost Monitoring

```sql
SELECT
    template,
    count(*) as total_jobs,
    avg(slide_count) as avg_slides,
    count(*) FILTER (WHERE status = 'done') as completed
FROM jobs
GROUP BY template
ORDER BY total_jobs DESC;
```

Estimated cost per carousel:
- Config gen: ~$0.004 (2 LLM calls)
- Images (hybrid_cover): ~$0.05-0.20 (cover via OpenRouter + content free via HTML)
- Images (ai_illustrated): ~$0.05-0.40 (all slides via OpenRouter)

---

## Adding New Templates

1. Create a new compose/render function in the worker
2. Add template name to validation in `main.py`:
   ```python
   if req.template not in ("ai_illustrated", "hybrid_cover", "your_new_template"):
       raise HTTPException(status_code=422, detail="...")
   ```
3. Add rendering logic in `carousel_worker.py` for the new template
4. Restart worker

---

## Backup

```bash
pg_dump -U cryptospike carousel_forge > /tmp/carousel_forge_backup_$(date +%Y%m%d).sql
```
