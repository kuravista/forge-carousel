#!/usr/bin/env python3
"""Carousel Forge — Background Worker.

Polls PostgreSQL for pending jobs, generates carousel slide images via
Browser VNC (ChatGPT, Agent Browser), uploads to R2, updates DB per slide.
"""
import sys
import os
import time
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "api"))

# Browser image (Agent Browser VNC) — shared module, proven pilot Aug 18 2026
sys.path.insert(0, str(PROJECT_ROOT.parent / "shared"))
BROWSER_IMAGE_ENABLED = os.environ.get("BROWSER_IMAGE_ENABLED", "false").lower() == "true"
browser_image = None
if BROWSER_IMAGE_ENABLED:
    try:
        import browser_image
    except Exception as e:
        print(f"  ⚠️ browser_image import failed: {e}")
        browser_image = None

from db import query_one, execute, query
# ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
# (uncomment + set BROWSER_IMAGE_ENABLED=false + pm2 restart to roll back)
# from config import (
#     FRIDAY_REMOTE_URL, FRIDAY_EXT_ID, FRIDAY_REMOTE_API_KEY,
#     SLIDE_COOLDOWN, MAX_SLIDE_RETRIES,
#     POLL_INTERVAL, PROVIDER_URLS,
#     IMAGE_POLL_INTERVAL, IMAGE_MAX_WAIT,
# )
# ── end friday remote ──
from config import (
    SLIDE_COOLDOWN, MAX_SLIDE_RETRIES,
    POLL_INTERVAL, PROVIDER_URLS,
    IMAGE_POLL_INTERVAL, IMAGE_MAX_WAIT,
)
import urllib.request
import base64

POLL_INTERVAL = 10

# ── OpenRouter Image API fallback ──
OPENROUTER_IMAGE_MODELS = [
    "google/gemini-2.5-flash-image",   # Nano Banana — ~$0.01, 5s, best text
    "bytedance-seed/seedream-4.5",     # Seedream — $0.04, 7s, high quality
]


def _generate_cover_via_openrouter(prompt: str, config: dict) -> bytes | None:
    """Fallback: generate cover image via OpenRouter Image API.

    Tries Nano Banana first, then Seedream.
    Returns JPEG bytes or None.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("      OpenRouter: no API key, skipping")
        return None

    # Enhance prompt with style hints from config
    palette = config.get("color_palette", [])
    style = config.get("visual_style", "")
    enhanced = prompt
    if style:
        enhanced += f", {style}"
    if palette:
        enhanced += f", color palette: {', '.join(palette[:3])}"
    enhanced += ", vertical 4:5 composition, Instagram carousel cover, high quality, clean minimalist design"

    for model in OPENROUTER_IMAGE_MODELS:
        try:
            print(f"      OpenRouter: trying {model}...")
            payload = json.dumps({
                "model": model,
                "prompt": enhanced,
            }).encode()
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/images",
                data=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )
            resp = urllib.request.urlopen(req, timeout=60)
            data = json.loads(resp.read())

            if "data" in data and data["data"]:
                img_data = data["data"][0]
                if "b64_json" in img_data:
                    img_bytes = base64.b64decode(img_data["b64_json"])
                    print(f"      OpenRouter ({model}): ✓ {len(img_bytes):,} bytes")
                    return img_bytes
                elif "url" in img_data:
                    # Download from URL
                    img_url = img_data["url"]
                    print(f"      OpenRouter ({model}): downloading from URL...")
                    dl_req = urllib.request.Request(img_url)
                    img_bytes = urllib.request.urlopen(dl_req, timeout=30).read()
                    print(f"      OpenRouter ({model}): ✓ {len(img_bytes):,} bytes")
                    return img_bytes

            print(f"      OpenRouter ({model}): no image in response")
        except Exception as e:
            print(f"      OpenRouter ({model}): {e}")

    return None


def _generate_cover_html_fallback(slide: dict, config: dict) -> bytes | None:
    """Last resort: render cover as HTML/CSS via Playwright.

    Treats it as a 'cover' layout but with special title styling.
    """
    try:
        from html_renderer import render_content_slide
        # Force layout to a content layout that works for covers
        cover_slide = dict(slide)
        cover_slide["layout"] = "stat_highlight"  # bold title center
        cover_slide["title"] = slide.get("overlay_text", slide.get("title", ""))
        cover_slide["body"] = slide.get("subtitle", "")
        img_bytes = render_content_slide(cover_slide, config)
        print(f"      HTML fallback: ✓ {len(img_bytes):,} bytes")
        return img_bytes
    except Exception as e:
        print(f"      HTML fallback: {e}")
        return None


# ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
# (uncomment + set BROWSER_IMAGE_ENABLED=false + pm2 restart to roll back)
# def _friday_cmd(cmd_type: str, timeout: int = 30, **extra) -> dict:
#     """Send a command to Friday Remote (with auth)."""
#     payload = {"extensionId": FRIDAY_EXT_ID, "type": cmd_type, **extra}
#     data = json.dumps(payload).encode()
#     headers = {"Content-Type": "application/json", "User-Agent": "CarouselForge/1.0"}
#     if FRIDAY_REMOTE_API_KEY:
#         headers["x-api-key"] = FRIDAY_REMOTE_API_KEY
#     req = urllib.request.Request(
#         f"{FRIDAY_REMOTE_URL}/command",
#         data=data,
#         headers=headers,
#     )
#     resp = urllib.request.urlopen(req, timeout=timeout)
#     return json.loads(resp.read())
#
#
# def _check_health() -> tuple[bool, int]:
#     """Check Friday Remote health. Returns (ok, extension_count)."""
#     try:
#         req = urllib.request.Request(f"{FRIDAY_REMOTE_URL}/health")
#         req.add_header("User-Agent", "CarouselForge/1.0")
#         resp = urllib.request.urlopen(req, timeout=10)
#         data = json.loads(resp.read())
#         ext = data.get("extensions", 0)
#         return ext > 0, ext
#     except Exception:
#         return False, 0
# ── end friday remote ──


def _generate_slide_image(prompt: str, provider: str):
    """Generate a slide image via Browser VNC (ChatGPT, Agent Browser).

    Returns: image bytes, "RATE_LIMIT" sentinel, or None.
    (Friday Remote version preserved in comments below.)
    """
    if BROWSER_IMAGE_ENABLED and browser_image:
        try:
            if browser_image.check_health():
                data = browser_image.generate_image(prompt, "chatgpt")
                if data:
                    print(f"      browser_vnc image ({len(data):,} bytes)")
                    return data
                print(f"      browser_vnc returned None")
            else:
                print(f"      browser_vnc not healthy")
        except Exception as e:
            print(f"      browser_vnc ERROR: {e}")
    return None


# ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
# (uncomment + set BROWSER_IMAGE_ENABLED=false + pm2 restart to roll back)
# def _generate_slide_image(prompt: str, provider: str) -> bytes | None:
#     """Generate a single image via Friday Remote.
#
#     Returns: JPEG image bytes, "RATE_LIMIT" sentinel, or None.
#     Always cleans up Friday Remote tabs on exit.
#     """
#     url = PROVIDER_URLS.get(provider, PROVIDER_URLS["gemini"])
#
#     # Cleanup previous tabs
#     _friday_cmd("cleanupFridayTabs")
#     time.sleep(2)
#
#     # Navigate
#     _friday_cmd("navigate", url=url)
#     time.sleep(5)
#
#     # Click input area FIRST — execCommand('insertText') requires focus
#     _friday_cmd("click", selector="div[contenteditable=true]")
#     time.sleep(1)
#
#     # Paste prompt
#     _friday_cmd("paste", text=prompt.strip())
#     time.sleep(2)
#
#     # Submit
#     _friday_cmd("pressEnter")
#
#     try:
#         # Poll for image
#         print(f"      polling (max {IMAGE_MAX_WAIT}s, every {IMAGE_POLL_INTERVAL}s)...")
#         start = time.time()
#         while time.time() - start < IMAGE_MAX_WAIT:
#             time.sleep(IMAGE_POLL_INTERVAL)
#             try:
#                 result = _friday_cmd("getImageData")
#
#                 # Friday Remote returns: { "type":"response", "success":true, "data":[ {src,height,width,alt}, ... ] }
#                 # Also handle alternative shapes for robustness
#                 images = result.get("data", [])
#                 if not images:
#                     images = result.get("result", {}).get("data", [])
#                 if not images:
#                     images = result.get("result", {}).get("images", [])
#                 if not images:
#                     images = result.get("images", [])
#
#                 # Filter: only real AI-generated images (skip SVG icons, tiny images)
#                 real_images = []
#                 for img in images:
#                     if isinstance(img, str):
#                         real_images.append(img)
#                         continue
#                     if not isinstance(img, dict):
#                         continue
#                     src = img.get("src") or img.get("url") or ""
#                     # Skip icons/SVGs (usually <200px, or .svg extension, or gstatic URLs)
#                     if ".svg" in src or "gstatic" in src:
#                         continue
#                     w = img.get("width", 0)
#                     h = img.get("height", 0)
#                     if w and h and (w < 400 or h < 400):
#                         continue
#                     if src:
#                         real_images.append(src)
#
#                 if real_images:
#                     img_url = real_images[0]
#                     elapsed = int(time.time() - start)
#                     print(f"      image found ({elapsed}s)! {img_url[:60]}...")
#                     dl = _friday_cmd("fetchImageAsBase64", url=img_url, timeout=95)
#                     # Response format: { "dataUrl": "data:image/jpeg;base64,..." }
#                     data_url = dl.get("dataUrl", "") or dl.get("result", {}).get("dataUrl", "")
#                     if data_url:
#                         # Strip "data:image/jpeg;base64," prefix
#                         import re as _re
#                         b64 = _re.sub(r"^data:image/\w+;base64,", "", data_url)
#                         if b64:
#                             img_bytes = base64.b64decode(b64)
#                             print(f"      downloaded ({len(img_bytes):,} bytes)")
#                             return img_bytes
#                     # Fallback: check raw base64 key
#                     b64 = dl.get("base64", "") or dl.get("result", {}).get("base64", "")
#                     if b64:
#                         img_bytes = base64.b64decode(b64)
#                         print(f"      downloaded ({len(img_bytes):,} bytes)")
#                         return img_bytes
#                     print(f"      download failed (no data), keys={list(dl.keys())}")
#             except Exception as e:
#                 print(f"      poll error: {e}")
#
#         # Check for rate limit
#         try:
#             page = _friday_cmd("getPageText")
#             text = str(page.get("result", {}).get("text", "")).lower()
#             if "limit" in text or "quota" in text or "penuh" in text:
#                 print(f"      RATE LIMIT detected on {provider}")
#                 return "RATE_LIMIT"  # special sentinel
#         except Exception:
#             pass
#
#         print(f"      timeout: no image after {IMAGE_MAX_WAIT}s")
#         return None
#     finally:
#         # Always close Friday Remote tabs - keeps Chrome clean
#         try:
#             _friday_cmd("cleanupFridayTabs")
#             print(f"      tabs cleaned up")
#         except Exception:
#             pass
# ── end friday remote ──



def _upload_to_r2(image_bytes: bytes, job_id: int, slide_n: int) -> str:
    """Upload image to R2. Returns R2 key."""
    # Reuse storage module
    sys.path.insert(0, str(PROJECT_ROOT / "api"))
    from storage import upload_image
    return upload_image(image_bytes, job_id, slide_n)


def _append_promo_slide(job_id: int, current_slides: list):
    """Append a random promo image as the final slide of a carousel.

    Auto-crops the image to 1080x1350 (4:5) and uploads to R2.
    Skips if: no promos in pool, or carousel already has 10 slides (Instagram limit).
    """
    # Instagram carousel max 10 slides
    if len(current_slides) >= 10:
        print(f"  Promo: skipping (already at 10 slides max)")
        return

    from promo_pool import get_random_promo_cropped

    promo_bytes = get_random_promo_cropped("carousel")
    if not promo_bytes:
        print(f"  Promo: no images in pool, skipping")
        return

    promo_n = len(current_slides)  # next slide index
    try:
        r2_key = _upload_to_r2(promo_bytes, job_id, promo_n)
    except Exception as e:
        print(f"  Promo: R2 upload FAILED: {e}")
        return

    # Append to slides JSONB
    slides = _get_current_slides(job_id)
    slides.append({
        "n": promo_n,
        "status": "done",
        "r2_key": r2_key,
        "type": "promo",
        "title": "Promo",
    })
    execute(
        "UPDATE jobs SET slides = %s WHERE id = %s",
        (json.dumps(slides, ensure_ascii=False), job_id),
    )
    print(f"  Promo: appended slide {promo_n} → {r2_key} ({len(promo_bytes):,} bytes)")


def process_job(job: dict):
    """Process a single carousel job — generate all slides."""
    job_id = job["id"]
    provider = job.get("provider", "gemini")
    topic = job.get("topic", "Untitled")
    template = job.get("template", "ai_illustrated")

    # Parse slides from DB
    slides = job.get("slides", [])
    if isinstance(slides, str):
        slides = json.loads(slides)

    # Parse full config (needed for HTML renderer — colors, visual_style, etc.)
    config = job.get("config", {})
    if isinstance(config, str):
        config = json.loads(config)

    print(f"\n{'='*60}")
    print(f"  Job #{job_id}: [{provider}] [{template}] {topic[:50]}")
    print(f"  {len(slides)} slides to generate")
    print(f"{'='*60}")

    rate_limited = False

    for slide in slides:
        n = slide.get("n", 0)

        # Skip already done
        if slide.get("status") == "done":
            print(f"  Slide {n}: already done, skipping")
            continue

        # ── Determine render method ──
        layout = slide.get("layout", "")
        is_cover = layout == "cover" or slide.get("type") == "cover"
        use_html = template == "hybrid_cover" and not is_cover

        if use_html:
            print(f"\n  Slide {n}/{len(slides)-1}: [{layout}] {slide.get('title', '')[:40]}")
        else:
            print(f"\n  Slide {n}/{len(slides)-1}: {slide.get('overlay_text', slide.get('title', ''))[:40]}")

        if rate_limited and not use_html:
            # Mark remaining Gemini slides as blocked
            _update_slide(job_id, n, status="failed", error="rate_limited")
            continue

        # ── HTML/CSS content slide (Playwright) ──
        if use_html:
            try:
                from html_renderer import render_content_slide
                img_bytes = render_content_slide(slide, config)
                r2_key = _upload_to_r2(img_bytes, job_id, n)
                _update_slide(job_id, n, status="done", r2_key=r2_key)
                print(f"  Slide {n}: DONE (HTML render) → {r2_key} ({len(img_bytes):,} bytes)")
            except Exception as e:
                _update_slide(job_id, n, status="failed", error=f"html_render: {e}")
                print(f"  Slide {n}: HTML render FAILED: {e}")
            # No cooldown needed for local render
            continue

        # ── Gemini cover slide (Friday Remote → OpenRouter → HTML fallback) ──
        prompt = slide.get("image_prompt", "")
        image_bytes = None
        render_method = "friday_remote"

        # Attempt 1: Friday Remote (Gemini)
        for attempt in range(1, MAX_SLIDE_RETRIES + 1):
            print(f"    [Friday Remote] Attempt {attempt}/{MAX_SLIDE_RETRIES}...")
            try:
                result = _generate_slide_image(prompt, provider)
            except Exception as e:
                print(f"    [Friday Remote] ERROR: {e}")
                result = None

            if result == "RATE_LIMIT":
                rate_limited = True
                break

            if result and isinstance(result, bytes):
                image_bytes = result
                break

            print(f"    [Friday Remote] Retry in 5s...")
            time.sleep(5)

        # Attempt 2: OpenRouter Image API fallback
        if not image_bytes:
            print(f"    [Fallback] Friday Remote failed → trying OpenRouter...")
            image_bytes = _generate_cover_via_openrouter(prompt, config)
            if image_bytes:
                render_method = "openrouter"

        # Attempt 3: HTML/CSS cover fallback (pure typography, no AI image)
        if not image_bytes:
            print(f"    [Fallback] OpenRouter failed → trying HTML cover...")
            image_bytes = _generate_cover_html_fallback(slide, config)
            if image_bytes:
                render_method = "html_fallback"

        # All methods failed
        if not image_bytes:
            if rate_limited:
                _update_slide(job_id, n, status="failed", error="rate_limited")
            else:
                _update_slide(job_id, n, status="failed", error="all_methods_failed")
            print(f"  Slide {n}: FAILED (all methods exhausted)")
            continue

        # ── Text overlay: composite hook text on AI image ──
        # Skip overlay for pure HTML fallback (already has text baked in)
        if render_method in ("friday_remote", "openrouter"):
            try:
                from html_renderer import render_cover_with_image
                hook_text = slide.get("overlay_text") or slide.get("title", "")
                subtitle = slide.get("overlay_subtitle") or slide.get("subtitle", "")
                print(f"    [Overlay] Compositing hook text: \"{hook_text[:50]}...\"")
                image_bytes = render_cover_with_image(image_bytes, slide, config)
                render_method += "+overlay"
            except Exception as e:
                print(f"    [Overlay] Failed (using raw image): {e}")

        # Upload to R2
        try:
            r2_key = _upload_to_r2(image_bytes, job_id, n)
            _update_slide(job_id, n, status="done", r2_key=r2_key, method=render_method)
            print(f"  Slide {n}: DONE ({render_method}) → {r2_key} ({len(image_bytes):,} bytes)")
        except Exception as e:
            _update_slide(job_id, n, status="failed", error=f"r2_upload: {e}")
            print(f"  Slide {n}: R2 upload FAILED: {e}")

        # Cooldown between Gemini slides only
        if n < len(slides) - 1:
            print(f"  Cooldown {SLIDE_COOLDOWN}s...")
            time.sleep(SLIDE_COOLDOWN)

    # ── Append promo slide (if enabled) ──
    config_data = config if isinstance(config, dict) else {}
    include_promo = config_data.get("include_promo", True)
    if include_promo:
        _append_promo_slide(job_id, slides)

    # Determine final status
    slides = _get_current_slides(job_id)
    done_count = sum(1 for s in slides if s.get("status") == "done")
    failed_count = sum(1 for s in slides if s.get("status") == "failed")
    total = len(slides)

    if done_count == total:
        final = "done"
        execute(
            "UPDATE jobs SET status = 'done', completed_at = NOW() WHERE id = %s",
            (job_id,),
        )
    elif rate_limited:
        final = "blocked"
        execute(
            "UPDATE jobs SET status = 'blocked', error = 'rate_limited' WHERE id = %s",
            (job_id,),
        )
    elif done_count > 0:
        final = "partial"
        execute(
            "UPDATE jobs SET status = 'partial', error = %s WHERE id = %s",
            (f"{failed_count} slides failed", job_id),
        )
    else:
        final = "failed"
        execute(
            "UPDATE jobs SET status = 'failed', error = 'all_slides_failed' WHERE id = %s",
            (job_id,),
        )

    print(f"\n  Job #{job_id}: {final.upper()} ({done_count}/{total} done, {failed_count} failed)")

    # Webhook
    webhook_url = job.get("webhook_url")
    if webhook_url and not job.get("webhook_sent"):
        try:
            payload = json.dumps({
                "job_id": job_id, "status": final,
                "slides_done": done_count, "slides_total": total,
            }).encode()
            req = urllib.request.Request(
                webhook_url, data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "CarouselForge/1.0"},
            )
            urllib.request.urlopen(req, timeout=10)
            execute("UPDATE jobs SET webhook_sent = true WHERE id = %s", (job_id,))
            print(f"  Webhook sent")
        except Exception as e:
            print(f"  Webhook failed: {e}")


def _update_slide(job_id: int, slide_n: int, status: str,
                  r2_key: str = None, error: str = None, method: str = None):
    """Update a single slide's status in the slides JSONB array."""
    slides = _get_current_slides(job_id)
    for s in slides:
        if s.get("n") == slide_n:
            s["status"] = status
            if r2_key:
                s["r2_key"] = r2_key
            if error:
                s["error"] = error
            if method:
                s["render_method"] = method
            break
    execute(
        "UPDATE jobs SET slides = %s WHERE id = %s",
        (json.dumps(slides, ensure_ascii=False), job_id),
    )


def _get_current_slides(job_id: int) -> list:
    """Get current slides state from DB."""
    row = query_one("SELECT slides FROM jobs WHERE id = %s", (job_id,))
    if not row:
        return []
    slides = row.get("slides", [])
    if isinstance(slides, str):
        slides = json.loads(slides)
    return slides


def _review_to_config(topic: str, content_context: dict, slide_count: int, template: str) -> dict:
    """Score + refine content_context, then convert to carousel config format.
    
    Uses the shared content_review module with the forge's own _call_llm.
    """
    import sys as _sys
    _shared = str(Path(__file__).resolve().parent.parent.parent / "shared")
    if _shared not in _sys.path:
        _sys.path.insert(0, _shared)
    from content_review import review_content
    
    # Use the forge's own LLM caller
    _sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
    from config_generator import _call_llm as _forge_llm
    
    print(f"  Content review: scoring user draft...")
    result = review_content(
        topic=topic,
        content_context=content_context,
        call_llm=_forge_llm,
    )
    
    content = result["content"]
    score = result["score"]
    status = result["status"]
    breakdown = result["score_breakdown"]
    
    print(f"  Content review: score={score}/100 status={status} revisions={result['revisions_made']}")
    print(f"  Breakdown: hook={breakdown['hook']} arc={breakdown['arc']} cta={breakdown['cta']} visual={breakdown['visual']} lang={breakdown['language']}")
    
    # Convert reviewed content to carousel config format
    slides_in = content.get("slides", [])
    slides_out = []
    
    for i, s in enumerate(slides_in):
        purpose = s.get("purpose", "")
        text = s.get("text") or s.get("main_text", "")
        visual = s.get("visual_prompt") or s.get("image_prompt", "")
        tone = s.get("emotional_tone") or s.get("tone", "")
        
        if i == 0:
            slide = {
                "n": 0,
                "type": "cover",
                "emotional_beat": "hook",
                "overlay_text": content.get("hook") or text,
                "supporting_text": text,
            }
            if visual:
                slide["image_prompt"] = visual
            elif template == "ai_illustrated":
                slide["image_prompt"] = f"Create image: {content.get('hook', text)}, vertical 4:5 composition, Instagram carousel cover, clean design"
        elif purpose in ("cta", "closing") or i == len(slides_in) - 1:
            slide = {
                "n": i,
                "type": "cta",
                "layout": "closing",
                "emotional_beat": "discussion_cta",
                "title": text,
                "body": "",
            }
        else:
            slide = {
                "n": i,
                "type": "point",
                "emotional_beat": purpose or "curiosity",
            }
            if template == "ai_illustrated":
                slide["overlay_text"] = text[:60] if len(text) > 60 else text
                slide["supporting_text"] = text
                slide["image_prompt"] = visual or f"Create image illustrating: {text}, vertical 4:5 composition, Instagram carousel slide"
            else:
                slide["layout"] = "numbered_tip"
                slide["title"] = text[:80] if len(text) > 80 else text
                slide["body"] = ""
        
        if tone:
            slide["emotional_tone"] = tone
        slides_out.append(slide)
    
    # Build config in carousel format
    config = {
        "topic": topic,
        "caption": content.get("cta", ""),
        "visual_style": "clean minimalist",
        "color_palette": ["#FF6B35", "#004E89", "#1A1A2E", "#FAFAFA"],
        "viral_score": {
            "curiosity": min(10, breakdown["hook"] // 10),
            "emotion": min(10, breakdown["arc"] // 10),
            "shareability": min(10, breakdown["cta"] // 10),
            "controversy": min(10, breakdown["language"] // 10),
            "observation_score": min(10, breakdown["language"] // 10),
        },
        "emotional_arc": [s.get("emotional_beat", "point") for s in slides_out],
        "slides": slides_out,
        "hook_analysis": {
            "selected_hook": content.get("hook", ""),
            "hook_type": "curiosity",
            "viral_angle": content.get("angle", ""),
            "pattern_interrupt": "",
            "key_statistics": [],
            "content_review_score": score,
            "content_review_status": status,
            "content_review_breakdown": breakdown,
            "content_review_revisions": result["revisions_made"],
        },
    }
    
    return config


def process_config_pending(job: dict):
    """Run viral LLM pipeline (Phase 1: hook analysis, Phase 2: carousel generation, Phase 3: validation).
    
    If content_context is present in the job config, score + refine it instead of
    generating from scratch, then convert to carousel config format.
    """
    job_id = job["id"]
    topic = job.get("topic", "Untitled")
    template = job.get("template", "hybrid_cover")
    slide_count = job.get("slide_count", 5)

    # Check for content_context in config
    existing_config = job.get("config", {})
    if isinstance(existing_config, str):
        existing_config = json.loads(existing_config)

    content_context = existing_config.get("content_context")

    print(f"\n{'='*60}")
    mode_label = "content_review" if content_context else "auto_generate"
    print(f"  Config Generation #{job_id} [{mode_label}] [{template}] {topic[:50]}")
    print(f"{'='*60}")

    max_config_retries = 3
    config = None
    last_error = ""
    
    for config_attempt in range(1, max_config_retries + 1):
        try:
            if config_attempt > 1:
                wait = config_attempt * 15
                print(f"  Config retry {config_attempt}/{max_config_retries} in {wait}s...")
                time.sleep(wait)
            
            if content_context:
                # Mode 2: Score + refine user draft, then convert to carousel config
                config = _review_to_config(topic, content_context, slide_count, template)
            else:
                # Mode 1: Full auto-generate from topic
                from config_generator import generate_carousel_config
                config = generate_carousel_config(topic, slide_count, template)
            break
        except json.JSONDecodeError as e:
            last_error = f"LLM returned invalid/empty response (likely rate-limited). {e}"
            print(f"  Config generation FAILED (attempt {config_attempt}): {last_error}")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                last_error = "OpenRouter rate limited (429). Too many requests."
            else:
                last_error = f"OpenRouter HTTP {e.code}: {e.reason}"
            print(f"  Config generation FAILED (attempt {config_attempt}): {last_error}")
        except Exception as e:
            last_error = str(e)
            print(f"  Config generation FAILED (attempt {config_attempt}): {last_error}")
    
    if not config:
        execute(
            "UPDATE jobs SET status = 'failed', error = %s WHERE id = %s",
            (f"config_generation: {last_error}", job_id),
        )
        print(f"  Config generation FAILED after {max_config_retries} attempts: {last_error}")
        return

    slides = config.get("slides", [])
    if len(slides) < 3:
        execute(
            "UPDATE jobs SET status = 'failed', error = 'too_few_slides' WHERE id = %s",
            (job_id,),
        )
        print(f"  Config generation FAILED: too few slides ({len(slides)})")
        return

    # Normalize slide numbering — LLM may output "last" for closing slide
    for i, s in enumerate(slides):
        if isinstance(s.get("n"), str) and not str(s["n"]).isdigit():
            s["n"] = i

    # Initialize slide statuses
    slide_init = []
    for s in slides:
        slide_entry = {
            "n": s["n"],
            "status": "pending",
            "error": None,
            "r2_key": None,
            "image_url": None,
        }
        for k, v in s.items():
            if k not in slide_entry:
                slide_entry[k] = v
        slide_init.append(slide_entry)

    # Update job with full config, slides, and viral scores
    # Preserve include_promo flag from initial config
    existing_config = job.get("config", {})
    if isinstance(existing_config, str):
        existing_config = json.loads(existing_config)
    config["include_promo"] = existing_config.get("include_promo", True)

    execute(
        """UPDATE jobs SET config = %s, caption = %s, visual_style = %s,
           color_palette = %s, slide_count = %s, slides = %s, status = 'pending'
           WHERE id = %s""",
        (
            json.dumps(config, ensure_ascii=False),
            config.get("caption"),
            config.get("visual_style"),
            json.dumps(config.get("color_palette", [])),
            len(slides),
            json.dumps(slide_init, ensure_ascii=False),
            job_id,
        ),
    )

    viral = config.get("viral_score", {})
    print(f"  ✓ Config ready. Viral: C={viral.get('curiosity','?')} E={viral.get('emotion','?')} S={viral.get('shareability','?')} | {len(slides)} slides → pending")


def get_next_pending() -> dict | None:
    """Atomically grab the next job to process (config_pending or pending)."""
    # Priority: config_pending first, then pending
    return execute(
        """UPDATE jobs SET status = CASE
               WHEN status = 'config_pending' THEN 'configuring'
               WHEN status = 'pending' THEN 'running'
             END, started_at = NOW(), attempt = attempt + 1
           WHERE id = (
             SELECT id FROM jobs
             WHERE status IN ('config_pending', 'pending')
             ORDER BY CASE WHEN status = 'config_pending' THEN 0 ELSE 1 END, id
             LIMIT 1 FOR UPDATE SKIP LOCKED
           )
           RETURNING *"""
    )


def main_loop():
    print("=" * 60)
    print("  Carousel Forge Worker")
    print(f"  Poll: {POLL_INTERVAL}s | Browser VNC: {BROWSER_IMAGE_ENABLED}")
    print("=" * 60)

    # Check image backend at startup (Browser VNC, replaces Friday Remote)
    browser_ok = False
    if BROWSER_IMAGE_ENABLED and browser_image:
        try:
            browser_ok = browser_image.check_health()
        except Exception:
            browser_ok = False
    if browser_ok:
        print(f"  Browser VNC: OK (chatgpt via Agent Browser)")
    else:
        print(f"  ⚠️  Browser VNC: not available — covers fall back to OpenRouter")

    while True:
        try:
            job = get_next_pending()
            if not job:
                time.sleep(POLL_INTERVAL)
                continue

            # Route based on job status
            status = job.get("status", "pending")
            if status == "configuring":
                process_config_pending(job)
            else:
                # Image-backend gate (Browser VNC; Friday Remote retired Aug 18)
                template = job.get("template", "ai_illustrated")
                browser_ok = False
                if BROWSER_IMAGE_ENABLED and browser_image:
                    try:
                        browser_ok = browser_image.check_health()
                    except Exception:
                        browser_ok = False
                if not browser_ok:
                    if template == "hybrid_cover":
                        print(f"\n  ⚠️  Browser VNC unavailable: cover will fall back to OpenRouter; content slides (HTML) proceed.")
                    else:
                        print(f"\n  ⚠️  Browser VNC unavailable. Blocking job #{job['id']}")
                        execute(
                            "UPDATE jobs SET status = 'blocked', error = 'browser_vnc_unavailable' WHERE id = %s",
                            (job["id"],),
                        )
                        time.sleep(POLL_INTERVAL)
                        continue

                process_job(job)

        except KeyboardInterrupt:
            print("\nWorker stopped")
            break
        except Exception as e:
            print(f"ERROR: {e}")
            import traceback
            traceback.print_exc()
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main_loop()
