# Carousel Forge — Architecture

Deep dive into the pipeline, modules, database schema, and infrastructure.

---

## Pipeline Deep Dive

### Overview

```
  topic ──► [Phase 0] Web Research ──► [Phase 1] Hook Analysis ──► [Phase 2] Carousel Gen
              DuckDuckGo (free)          OpenRouter DeepSeek-V3        OpenRouter DeepSeek-V3
              ~3s                        ~5s                           ~8s
              ID + EN searches           10 hooks → score → winner     emotional arc → slide content
                                                                              │
                                                                              ▼
                                                                   [Phase 3] Validation
                                                                   viral score check
                                                                   regenerate if below threshold (max 2)
                                                                              │
                                                                              ▼
                                                                   config_ready (JSONB in DB)
                                                                   status → running
                                                                              │
                    ┌────────────────────────────────────────────────────────────┤
                    │                                                            │
                    ▼                                                            ▼
          ┌──────────────────┐                                    ┌──────────────────────┐
          │  ai_illustrated  │                                    │   hybrid_cover        │
          │                  │                                    │                       │
          │  ALL slides via  │                                    │  Cover via Gemini     │
          │  Friday Remote   │                                    │  Content via HTML/CSS │
          │  (Gemini/ChatGPT)│                                    │  (Playwright)         │
          │       │          │                                    │       │               │
          │    FAIL?         │                                    │  html_renderer.py     │
          │       ↓          │                                    │  1080×1350 (native)   │
          │  OpenRouter      │                                    │  JPEG (DPI 1x)        │
          │  fallback        │                                    │                       │
          └────────┬─────────┘                                    └───────────┬───────────┘
                   │                                                          │
                   ▼                                                          ▼
              R2 Upload per slide: carousel-forge/{job_id}/slide_{n}.jpg
                   │
                   ▼
              status → done
```

---

## Config Generator (4-Phase LLM Pipeline)

### Phase 0: Web Research

Searches DuckDuckGo (free, no API key) for real-world data on the topic.

- Searches in **both Indonesian and English** for richer results
- Queries: `"{topic} fakta studi data"` + `"{topic} psychology research study statistics"`
- Deduplicates results by title similarity (first 60 chars)
- Returns top 10 unique snippets as research context

### Phase 1: Hook Analysis

**Goal:** Find the MOST viral angle for the carousel.

Process:
1. **Audience Belief Map** — identify 3-5 common beliefs about the topic
2. **Contrarian Angle Hunt** — find opposite/surprising twists for each belief
3. **Generate 10 Hooks** across 5 types: `curiosity`, `contrarian`, `identity`, `fear`, `prediction`
4. **Score Each Hook**: curiosity (0-10), emotion (0-10), shareability (0-10)
5. **Select Winner** — highest combined score
6. **Write Caption** — Instagram caption with the winning hook

Uses the research context from Phase 0 to ground hooks in real data.

### Phase 2: Carousel Generation

**Goal:** Build the slide-by-slide carousel content using the winning hook.

Key feature: **Adaptive Emotional Arcs** — the narrative structure adapts to the slide count:

| Slides | Arc |
|---|---|
| 3 | hook → hidden_truth → discussion_cta |
| 4 | hook → problem → reframe → discussion_cta |
| 5 | hook → curiosity → problem → reframe → discussion_cta |
| 6 | hook → curiosity → problem → escalation → reframe → discussion_cta |
| 7 | hook → curiosity → problem → escalation → hidden_truth → reframe → discussion_cta |
| 8 | hook → curiosity → problem → escalation → hidden_truth → reframe → actionable → discussion_cta |
| 9 | hook → curiosity → problem → escalation → hidden_truth → pattern_interrupt → reframe → actionable → discussion_cta |
| 10 | hook → curiosity → problem → escalation → hidden_truth → pattern_interrupt → reframe → actionable → conclusion → discussion_cta |

**Generic Language Blacklist** (17 banned phrases):

The LLM is explicitly told to NEVER use these generic Indonesian filler phrases:
- penting untuk diketahui, berikut beberapa, dalam artikel ini, ada beberapa cara
- salah satu faktor, penting untuk memahami, perlu diperhatikan, tidak dapat dipungkiri
- sebagai berikut, oleh karena itu, tidak kalah penting, perlu kita ketahui
- hal yang perlu, pada kesempatan kali ini, yuk simak, simak ulasan, tentunya

### Phase 3: Validation

Checks viral scores of the generated carousel. If below threshold, regenerates (max 2 retries).

---

## Templates

### 1. ai_illustrated

**ALL slides** are AI-generated images via Friday Remote (Gemini/ChatGPT browser automation).

Flow per slide:
1. Build image prompt from slide content + visual style + color palette
2. Send to Friday Remote: `navigate → paste → pressEnter → poll → download`
3. On failure → OpenRouter fallback: `gemini-2.5-flash-image` (~$0.01) → `seedream-4.5` (~$0.04)
4. Upload to R2

### 2. hybrid_cover

**Cover slide** via Gemini (AI image), **content slides** via HTML/CSS renderer.

Cover: same as ai_illustrated (Friday Remote → OpenRouter fallback)

Content slides use `html_renderer.py` (Playwright headless Chromium):
- Renders at native **1080×1350** (`device_scale_factor=1`, was 2x previously → now Repliz-compliant)
- Design system: "Quiet Premium Editorial"

---

## HTML Renderer Design System

**Design Philosophy:** "Quiet Premium Editorial"

### Typography
- **Fraunces** (variable serif, optical sizing 9-144) — titles, numbers, display text
- **DM Sans** — body text, secondary information
- **JetBrains Mono** — labels, slide numbers, brand tags

### Color System
- Single flat accent colors per carousel (from LLM color palette)
- **NO gradients**, **NO dual-accent pairs**
- Semantic color tokens for comparisons (`--negative` / `--positive`)
- Dark and light backgrounds derived from palette

### Layout Principles
- Left-aligned **F-pattern** for editorial reading rhythm
- Subtle **paper-grain dot texture** overlay (28px grid, 0.45 opacity)
- Generous padding: 100px top, 80px sides
- Progress bar at bottom + swipe cue at right edge

### Shared Elements
- Slide number (top-right, JetBrains Mono, 12px, uppercase, 0.18em tracking)
- Brand tag (bottom-left, JetBrains Mono, 12px)
- Progress bar (bottom, shows carousel position)

### Layout Types
The renderer supports multiple content layouts:
- `stat_highlight` — bold title centered, for cover/key stats
- `comparison` — side-by-side with semantic colors
- `quote` — large quote with attribution
- `list` — numbered/bulleted list with hierarchy
- `text` — clean paragraph layout

---

## Module Reference
### api/main.py — FastAPI Gateway

7 endpoints. Validates API key, creates jobs, serves playground. Includes `RequestLoggingMiddleware` that logs every HTTP request to `api_logs` table.

### api/request_logger.py — Request Logging Middleware

Starlette `BaseHTTPMiddleware` that intercepts every request/response cycle. Captures method, path, status, IP, API key prefix, latency, query params, request body (POST/PUT, cap 10KB), and error detail for 4xx/5xx. Non-blocking — logging failures are silently swallowed.

### api/config.py — Configuration
- `API_PORT`: 8040
- `SLIDE_COOLDOWN`: 15s between slides
- `MAX_SLIDE_RETRIES`: 2 per slide
- `IMAGE_POLL_INTERVAL`: 5s
- `IMAGE_MAX_WAIT`: 120s
- `POLL_INTERVAL`: 10s (worker)

### api/config_generator.py — 4-Phase LLM Pipeline
The viral content engine. Uses OpenRouter DeepSeek-V3 (~$0.004/carousel).
Exports `generate_carousel_config(topic, slide_count)` → returns full config JSON.

### api/html_renderer.py — HTML/CSS Slide Renderer
Playwright headless Chromium screenshot at native **1080×1350** (`device_scale_factor=1`). Used by hybrid_cover template for content slides.
Exports `render_content_slide(slide, config)` → JPEG bytes.

### api/friday_remote.py — Friday Remote Image Gen
Browser automation: `cleanupFridayTabs → navigate → paste → pressEnter → poll getImageData → fetchImageAsBase64`.

### api/storage.py — R2 Storage
- `upload_image(bytes, job_id, slide_n, ext)` → R2 key `carousel-forge/{job_id}/slide_{n}.{ext}`
- `get_public_url(r2_key)` → public URL or 7-day presigned URL

### api/db.py, api/auth.py — Same pattern as Image Forge

### worker/carousel_worker.py — Background Worker
1. Polls DB every 10s for `config_pending` jobs
2. Runs 4-phase LLM pipeline
3. For each slide: generate image (Friday Remote → OpenRouter fallback → HTML renderer fallback)
4. 15s cooldown between slides, max 2 retries per slide
5. Upload to R2, update slides JSONB
6. Status → done when all slides complete

---

## Database Schema

**Database:** `carousel_forge` on PostgreSQL (localhost:5432)
**User:** `cryptospike`

### Table: `jobs`

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | integer | NO | nextval | Auto-increment PK |
| `topic` | text | NO | null | Carousel topic |
| `provider` | text | NO | `'gemini'` | `"gemini"` or `"chatgpt"` |
| `config` | jsonb | YES | null | Full carousel config from LLM (slides, hooks, etc.) |
| `caption` | text | YES | null | Instagram caption |
| `visual_style` | text | YES | null | Visual style from LLM |
| `color_palette` | jsonb | YES | `'[]'` | Color hex codes from LLM |
| `slide_count` | integer | YES | `5` | Number of slides (3-10) |
| `slides` | jsonb | YES | `'[]'` | Per-slide status tracking |
| `status` | text | NO | `'pending'` | Job status |
| `template` | text | YES | `'ai_illustrated'` | `"ai_illustrated"` or `"hybrid_cover"` |
| `error` | text | YES | null | Error message |
| `attempt` | integer | YES | `0` | Retry count |
| `webhook_url` | text | YES | null | Callback URL |
| `webhook_sent` | boolean | YES | `false` | Webhook delivery status |
| `created_at` | timestamptz | YES | `now()` | Creation time |
| `started_at` | timestamptz | YES | null | Processing start |
| `completed_at` | timestamptz | YES | null | Completion time |

### slides JSONB Structure

```json
[
  {
    "n": 1,
    "type": "hook",
    "status": "done",
    "r2_key": "carousel-forge/23/slide_1.jpg",
    "image_url": "https://r2-url/slide_1.jpg",
    "error": null,
    "title": "Slide title from LLM",
    "body": "Slide body text",
    "overlay_text": "Text to overlay on image"
  },
  ...
]
```

### Table: `api_logs`

Automatically logs every HTTP request to the API via `RequestLoggingMiddleware`.

| Column | Type | Description |
|---|---|---|
| `id` | SERIAL PK | Auto-increment |
| `timestamp` | TIMESTAMPTZ | When request was received |
| `method` | TEXT | HTTP method (GET/POST) |
| `path` | TEXT | Request path |
| `status_code` | INTEGER | HTTP response status |
| `source_ip` | TEXT | Client IP |
| `api_key_prefix` | TEXT | First 8 chars of API key |
| `latency_ms` | INTEGER | Round-trip processing time |
| `user_agent` | TEXT | Client User-Agent (truncated to 500 chars) |
| `error` | TEXT | Error detail for 4xx/5xx responses |
| `query_params` | TEXT | URL query string |
| `request_body` | TEXT | POST/PUT body (cap 10KB) |

**Indexes:** `timestamp DESC`, `status_code`, `path`

Logging is non-blocking — failures are silently swallowed to never crash the API.

### Status Flow

```
config_pending ──► running ──► done
                      │
                      ▼
                   failed
```

---

## Infrastructure

### PM2

```bash
pm2 list
#  carousel-forge-api     │ fork │ :8040 │ online
#  carousel-forge-worker  │ fork │       │ online
```

### Caddy

```caddyfile
handle_path /api/carousel/* {
    reverse_proxy 127.0.0.1:8040
}
```

### Storage (Cloudflare R2)

- Bucket: `sosmed`
- Key pattern: `carousel-forge/{job_id}/slide_{n}.jpg`
- Public URL via `R2_PUBLIC_URL` env or 7-day presigned URL

### External Services

| Service | Purpose | Cost |
|---|---|---|
| OpenRouter (DeepSeek-V3) | LLM text gen (hooks, carousel content) | ~$0.004/carousel |
| Friday Remote | Browser automation image gen | FREE (unreliable) |
| OpenRouter (Image API) | Image gen fallback | $0.01-0.04/slide |
| DuckDuckGo | Web research | FREE |
