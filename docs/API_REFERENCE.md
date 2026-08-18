# Carousel Forge — API Reference

**Base URL:** `https://sosmed.wuz.web.id/api/carousel`
**Auth:** All endpoints except `/playground` require header `X-API-Key: cf-...`

The API key is hardcoded as a default in `api/config.py` and can be overridden via the `CAROUSEL_FORGE_API_KEY` env var (set in `~/.hermes/.env`).

---

## Endpoints Overview

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/playground` | No | Interactive web UI (API key injected server-side) |
| GET | `/health` | Yes | System health + Friday Remote status |
| POST | `/jobs` | Yes | Create carousel job |
| GET | `/jobs/{id}` | Yes | Get job status + slide images |
| GET | `/jobs` | Yes | List jobs (with filters) |
| POST | `/jobs/{id}/retry` | Yes | Retry a failed/blocked job |
| GET | `/logs` | Yes | Query API request logs (filter, paginate) |

---

## POST /jobs — Create Carousel Job

Submit a new carousel job. Returns instantly — the 4-phase LLM pipeline and image generation run in the background worker.

### Request Body

| Field | Type | Default | Description |
|---|---|---|---|
| `topic` | string | *(required)* | Topic for the carousel. Triggers the full pipeline: web research → hook analysis → carousel generation → image rendering. |
| `provider` | string | `"gemini"` | Image-gen provider for Friday Remote: `"gemini"` or `"chatgpt"`. |
| `slide_count` | int | `5` | Number of slides. Must be `3–10` (inclusive). |
| `template` | string | `"ai_illustrated"` | Template: `"ai_illustrated"` (all slides AI images) or `"hybrid_cover"` (cover AI + content HTML/CSS). |
| `webhook_url` | string? | `null` | Optional callback URL (POST on completion). |

> **Recommended:** `template: "hybrid_cover"`. Only one AI image is needed (the cover); content slides are rendered locally via Playwright, so it's faster, cheaper, and resilient to image-gen rate limits.

### Example Request

```json
{
  "topic": "Mengapa Orang Pintar Sering Gagal dalam Bisnis",
  "provider": "gemini",
  "slide_count": 5,
  "template": "hybrid_cover"
}
```

### Response (201 Created)

```json
{
  "job_id": 23,
  "status": "config_pending",
  "topic": "Mengapa Orang Pintar Sering Gagal dalam Bisnis",
  "provider": "gemini",
  "caption": null,
  "visual_style": null,
  "color_palette": [],
  "slide_count": 5,
  "slides_done": 0,
  "slides": [],
  "error": null,
  "created_at": "2026-07-04T12:00:00Z",
  "completed_at": null
}
```

Initial status is `"config_pending"`. Once the worker finishes the LLM pipeline, the job moves to `"pending"`, then `"running"` as slides are rendered.

### Errors

| Status | Detail |
|---|---|
| 401 | Invalid or missing API key |
| 422 | Provider must be 'gemini' or 'chatgpt' |
| 422 | Template must be 'ai_illustrated' or 'hybrid_cover' |
| 422 | slide_count must be 3–10 (Pydantic validation) |

---

## GET /jobs/{id} — Get Job

Returns full job state including generated caption, visual style, color palette, and per-slide image URLs.

### Response

| Field | Type | Description |
|---|---|---|
| `job_id` | int | Job ID |
| `status` | string | Job status (see flow below) |
| `topic` | string | Original topic |
| `provider` | string | `"gemini"` or `"chatgpt"` |
| `caption` | string? | Instagram caption (Indonesian, 100–200 words + hashtags). `null` until config generation completes. |
| `visual_style` | string? | Short visual-style name from the LLM (e.g. `"minimalist flat design"`) |
| `color_palette` | string[] | Color tokens from the LLM (accent, secondary, dark text, light bg) |
| `slide_count` | int | Number of slides |
| `slides_done` | int | Count of slides with `status: "done"` |
| `slides` | SlideInfo[] | Per-slide objects (see below) |
| `error` | string? | Error message if failed |
| `created_at` | datetime | Job creation time |
| `completed_at` | datetime? | Job completion time |

### SlideInfo object

Each `slides[]` entry. The model allows arbitrary extra fields (layout, title, body, number, stat_value, emotional_beat, open_loop, image_prompt, overlay_text, etc.) because the LLM output and layout types vary per slide.

| Field | Type | Description |
|---|---|---|
| `n` | int | Slide index (0-based) |
| `type` | string | Slide role: `cover`, `point`, `data`, `quote`, `comparison`, `cta`, etc. |
| `status` | string | `pending`, `done`, or `failed` |
| `r2_key` | string? | R2 object key (e.g. `carousel-forge/23/slide_0.jpg`) |
| `image_url` | string? | Public or presigned R2 URL |
| `error` | string? | Per-slide error if failed |
| `render_method` | string? | *(extra)* How rendered: `friday_remote`, `openrouter`, `html_fallback`, `friday_remote+overlay`, `openrouter+overlay`, `html_render` |

### Status Flow

```
            config_pending ──► configuring ──► pending ──► running ──► done
            (job created)     (worker grabs    (config        (render)     │
                               for LLM gen)     ready)                     │
                                                                          │
                                          ┌───────────────────────────────┤
                                          ▼               ▼               ▼
                                       partial        blocked          failed
                                  (some slides    (Friday Remote    (config gen
                                   failed)         no extension /    failed / all
                                                   rate-limited)     slides failed)
```

| Status | Meaning |
|---|---|
| `config_pending` | Job created, waiting for the worker to run the LLM pipeline |
| `configuring` | Worker grabbed the job and is generating carousel config |
| `pending` | Config ready, slides queued for rendering |
| `running` | Worker is rendering slides |
| `done` | All slides complete |
| `partial` | Some slides succeeded, some failed |
| `blocked` | Friday Remote has no browser extension (AI-illustrated only), or rate-limited |
| `failed` | Config generation failed, or all slides failed |
| `cancelled` | Manually cancelled |

---

## GET /jobs — List Jobs

### Query Parameters

| Param | Type | Default | Description |
|---|---|---|---|
| `status` | string? | null | Filter by status: `config_pending`, `configuring`, `pending`, `running`, `done`, `partial`, `blocked`, `failed`, `cancelled` |
| `limit` | int | 20 | Max results (capped at 100) |

### Example

```
GET /jobs?status=done&limit=5
```

### Response

```json
{
  "jobs": [ { ...job_response }, { ...job_response } ],
  "total": 2
}
```

Jobs are ordered by `id DESC` (newest first).

---

## POST /jobs/{id}/retry — Retry Failed/Blocked Job

Resets a job so the worker picks it up again. Only works on jobs with status `"failed"` or `"blocked"`.

**Behavior:**
- Resets job status → `pending`.
- Resets each slide with `status: "failed"` back to `pending` (clears its `error`, `r2_key`, `image_url`).
- Clears job-level `error` and resets `attempt` to 0.

> Note: config generation is **not** re-run — only failed slides are retried. If config generation itself failed, the job has no slides to retry and will need to be re-submitted.

### Errors

| Status | Detail |
|---|---|
| 404 | Job not found |
| 400 | Can only retry failed/blocked jobs |

---

## GET /health — System Health

```json
{
  "status": "ok",
  "queue_depth": 2,
  "friday_remote_ok": true,
  "friday_extensions": 1
}
```

- `queue_depth`: total jobs in `config_pending` + `pending` + `running`.
- `friday_remote_ok`: whether Friday Remote has an active browser extension.
- `friday_extensions`: number of connected extensions (0 = image gen via Friday Remote will fail).
- `status`: `"ok"` normally, `"degraded"` if the health check itself errors.

---

## GET /logs — API Request Logs

Query structured API request logs. Every HTTP request to the API is automatically logged.

### Query Parameters

| Param | Type | Default | Description |
|---|---|---|---|
| `status_code` | int? | null | Filter by HTTP status code (e.g., `401`, `500`) |
| `path_filter` | string? | null | Filter by path substring (e.g., `jobs`, `health`) |
| `limit` | int | `50` | Max rows (capped at 500) |
| `offset` | int | `0` | Pagination offset |

### Response

```json
{
  "logs": [
    {
      "id": 5,
      "timestamp": "2026-07-14T23:19:28.303Z",
      "method": "POST",
      "path": "/jobs",
      "status_code": 200,
      "source_ip": "127.0.0.1",
      "api_key_prefix": "cf-dev-f...",
      "latency_ms": 13,
      "user_agent": "curl/7.81.0",
      "error": null,
      "query_params": null,
      "request_body": "{\"topic\":\"...\",\"template\":\"hybrid_cover\"}"
    }
  ],
  "count": 1
}
```

### Logged Fields

| Field | Description |
|---|---|
| `method` | HTTP method (GET/POST) |
| `path` | Request path (`/jobs`, `/health`, `/logs`) |
| `status_code` | HTTP response status |
| `source_ip` | Client IP |
| `api_key_prefix` | First 8 chars of API key (not full key) |
| `latency_ms` | Round-trip processing time |
| `user_agent` | Client User-Agent string |
| `error` | Error detail for 4xx/5xx responses |
| `query_params` | URL query string (e.g., `limit=5&status=done`) |
| `request_body` | POST/PUT body (cap 10KB) |

---

## GET /playground — Interactive UI

No auth required. Serves `api/playground.html` with the API key injected server-side (the `__API_KEY__` placeholder is replaced with the configured `API_KEY`). Lets you submit jobs by topic and watch slides render in a live grid.

---

## Webhook (Optional)

If `webhook_url` is provided on job creation, the worker POSTs to that URL when the job reaches a terminal state (`done`, `partial`, `blocked`, or `failed`).

```json
{
  "job_id": 23,
  "status": "done",
  "slides_done": 5,
  "slides_total": 5
}
```

The worker sets `webhook_sent = true` on success. A webhook failure is logged but does not fail the job.

---

## JavaScript Integration Example

```javascript
const API_BASE = "https://sosmed.wuz.web.id/api/carousel";
const API_KEY = "cf-...";

// 1. Submit job
const res = await fetch(`${API_BASE}/jobs`, {
  method: "POST",
  headers: {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json",
  },
  body: JSON.stringify({
    topic: "Cara Mengatur Keuangan untuk Anak Muda",
    template: "hybrid_cover",
    slide_count: 5,
  }),
});
const job = await res.json();

// 2. Poll for completion (or use webhook)
const poll = async () => {
  const r = await fetch(`${API_BASE}/jobs/${job.job_id}`, {
    headers: { "X-API-Key": API_KEY },
  });
  const data = await r.json();
  if (data.status === "done") return data;
  if (data.status === "failed") throw new Error(data.error);
  await new Promise((r) => setTimeout(r, 5000));
  return poll();
};

const result = await poll();
const imageUrls = result.slides
  .filter((s) => s.status === "done")
  .map((s) => s.image_url);
console.log("Carousel ready:", imageUrls);
```

---

## Templates Recap

- **`ai_illustrated`** — Every slide is an AI-generated image (Gemini via Friday Remote, OpenRouter fallback, then HTML fallback). Slides share one visual style and color palette. Slower (~200s for 5 slides) and may be blocked by image-gen rate limits.
- **`hybrid_cover`** — Cover slide is an AI image with overlaid hook text; content slides are pure HTML/CSS typography rendered locally via Playwright. Fast (~45s for 5 slides), cheap, and reliable. **Recommended.**
