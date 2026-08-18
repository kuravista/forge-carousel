"""Image Forge — Friday Remote image generation service.

Controls Gemini/ChatGPT via Friday Remote browser automation to generate images.
Pattern: navigate → paste prompt → pressEnter → poll getImageData → fetchImageAsBase64

Auth: all /command calls require x-api-key header (FRIDAY_API_KEY from env).
      /health is public (no auth) — used for extension presence check only.
      A full health check also verifies /command is reachable (auth OK).
"""
import base64
import json
import time
import urllib.request
import urllib.error

from config import (
    FRIDAY_REMOTE_URL, FRIDAY_EXT_ID, FRIDAY_REMOTE_API_KEY,
    PROVIDER_URLS, IMAGE_POLL_INTERVAL, IMAGE_MAX_WAIT,
)


def _auth_headers() -> dict:
    """Base headers for all authenticated Friday Remote requests."""
    return {
        "Content-Type": "application/json",
        "User-Agent": "ImageForge/1.0",
        "x-api-key": FRIDAY_REMOTE_API_KEY,
    }


def _send_command(cmd_type: str, **extra) -> dict:
    """Send an authenticated command to Friday Remote."""
    payload = {"extensionId": FRIDAY_EXT_ID, "type": cmd_type, **extra}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{FRIDAY_REMOTE_URL}/command",
        data=data,
        headers=_auth_headers(),
    )
    resp = urllib.request.urlopen(req, timeout=30)
    return json.loads(resp.read())


def check_health() -> bool:
    """Check if Friday Remote is healthy: extension present AND /command auth OK.

    Two-step check:
    1. GET /health (no auth) — verifies extension is connected
    2. POST /command list (auth required) — verifies API key is accepted
    Returns True only if BOTH pass.
    """
    try:
        # Step 1: extension presence (public endpoint)
        req = urllib.request.Request(f"{FRIDAY_REMOTE_URL}/health")
        req.add_header("User-Agent", "ImageForge/1.0")
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read())
        if data.get("extensions", 0) < 1:
            print("  Friday Remote: no extension connected")
            return False

        # Step 2: verify /command auth works
        _send_command("list")
        return True

    except urllib.error.HTTPError as e:
        if e.code == 401:
            print(f"  Friday Remote: /command auth failed (401) — check FRIDAY_API_KEY")
        else:
            print(f"  Friday Remote: HTTP {e.code} on health check")
        return False
    except Exception as e:
        print(f"  Friday Remote: unreachable ({e})")
        return False


def _normalize_prompt_for_gemini(prompt: str) -> str:
    """Gemini sometimes needs slight cleanup."""
    return prompt.strip()


def _normalize_prompt_for_chatgpt(prompt: str) -> str:
    """ChatGPT custom GPT needs slight cleanup."""
    return prompt.strip()


def generate_image(prompt: str, provider: str = "gemini") -> bytes | None:
    """Generate a single image via Friday Remote.

    Returns: JPEG image bytes, or None on failure.
    Always cleans up Friday Remote tabs on exit.
    """
    if not check_health():
        raise Exception("Friday Remote not healthy or no extension connected")

    url = PROVIDER_URLS.get(provider, PROVIDER_URLS["gemini"])
    print(f"    [{provider}] cleanup tabs...")
    _send_command("cleanupFridayTabs")

    print(f"    [{provider}] navigate to {url[:50]}...")
    _send_command("navigate", url=url)
    time.sleep(5)

    if provider == "gemini":
        clean_prompt = _normalize_prompt_for_gemini(prompt)
    else:
        clean_prompt = _normalize_prompt_for_chatgpt(prompt)

    # Click on the input element FIRST — execCommand('insertText') requires focus
    print(f"    [{provider}] click input area...")
    _send_command("click", selector="div[contenteditable=true]")
    time.sleep(1)

    print(f"    [{provider}] paste prompt ({len(clean_prompt)} chars)...")
    _send_command("paste", text=clean_prompt)
    time.sleep(2)

    print(f"    [{provider}] press enter...")
    _send_command("pressEnter")

    try:
        print(f"    [{provider}] polling for image (max {IMAGE_MAX_WAIT}s)...")
        start = time.time()
        while time.time() - start < IMAGE_MAX_WAIT:
            time.sleep(IMAGE_POLL_INTERVAL)
            try:
                result = _send_command("getImageData")
                # Response format: {"type":"response","success":true,"data":[{"src":...,"width":...,"height":...}]}
                raw_images = result.get("data", [])
                if not raw_images:
                    raw_images = result.get("result", {}).get("images", [])
                # Filter out SVG icons / tracking pixels / Gemini sparkle logos
                real_images = []
                for img in raw_images:
                    if isinstance(img, str):
                        src = img
                    else:
                        src = img.get("src") or img.get("url") or ""
                    if not src:
                        continue
                    # Skip SVGs, gstatic logos, tiny icons (< 200px)
                    if "svg" in src.lower() or "gstatic" in src.lower():
                        continue
                    if isinstance(img, dict):
                        w = img.get("width", 0) or 0
                        h = img.get("height", 0) or 0
                        if w and h and (w < 200 or h < 200):
                            continue
                    real_images.append(src)
                if real_images:
                    img_url = real_images[0]
                    elapsed = int(time.time() - start)
                    print(f"    [{provider}] image found ({elapsed}s)! downloading...")
                    dl = _send_command("fetchImageAsBase64", url=img_url)
                    # Response: {"success":true,"dataUrl":"data:image/jpeg;base64,/9j/..."}
                    raw_b64 = dl.get("dataUrl") or dl.get("result", {}).get("base64", "") or dl.get("base64", "")
                    if raw_b64:
                        # Strip data URL prefix if present (e.g. "data:image/jpeg;base64,...")
                        if "," in raw_b64 and raw_b64.startswith("data:"):
                            raw_b64 = raw_b64.split(",", 1)[1]
                        return base64.b64decode(raw_b64)
            except Exception as e:
                print(f"    [{provider}] poll error: {e}")
                continue

        # Check for rate limit
        try:
            page = _send_command("getPageText")
            text = page.get("result", {}).get("text", "")
            if "limit" in text.lower() or "quota" in text.lower():
                raise Exception(f"Rate limit detected on {provider}")
        except Exception:
            pass

        print(f"    [{provider}] timeout: no image after {IMAGE_MAX_WAIT}s")
        return None
    finally:
        # Always close Friday Remote tabs — keeps Chrome clean
        try:
            _send_command("cleanupFridayTabs")
            print(f"    [{provider}] tabs cleaned up")
        except Exception:
            pass
