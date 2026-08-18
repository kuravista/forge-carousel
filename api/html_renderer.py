"""Carousel Forge — HTML/CSS slide renderer (Playwright).

Renders content slides as 1080×1350 JPEG using Playwright headless Chromium.
Cover slides go through Gemini (Friday Remote); content slides use this module.

Design philosophy: "Quiet Premium Editorial"
- Typography-first: Fraunces (variable serif) + DM Sans + JetBrains Mono
- Single flat accent colors (NO gradients, NO dual-accent pairs)
- No card panels, no floating orbs, no corner brackets
- Subtle paper-grain dot texture
- Left-aligned F-pattern layouts for editorial rhythm
- Progress bar + swipe cue for carousel navigation
- Semantic color tokens for comparison (--negative / --positive vs hardcoded)
"""
import json
from pathlib import Path

# ─── Constants ──────────────────────────────────────────────────────────

SLIDE_W = 1080
SLIDE_H = 1350

# ─── Font loading ───────────────────────────────────────────────────────
# Fraunces (variable serif, optical sizing) | DM Sans (body) | JetBrains Mono (labels)

_FONT_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400..600;1,9..144,400..600&family=DM+Sans:opsz,wght@9..40,400..700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">'
)

# ─── CSS base ────────────────────────────────────────────────────────────
#
# Design system: "Quiet Premium Editorial"
#   1. FONTS — Fraunces serif (variable opsz 72→144) for titles/numbers,
#      DM Sans for body text, JetBrains Mono for labels
#   2. COLORS — single flat accent system. NO gradient text, NO dual-accent pairs.
#      Semantic tokens everywhere: comparison uses --negative/--positive vars
#   3. BACKGROUND — bare bg with subtle paper-grain dot texture. No orbs, no cards.
#   4. LAYOUT — left-aligned F-pattern. Content flows vertically, not centered.
#   5. SHARED — progress bar (bottom) + swipe cue (right edge) + brand tag
#   6. VERSATILE — works for any topic. No imagery, pure typographic design.

_BASE_CSS = """
* { margin: 0; padding: 0; box-sizing: border-box; }

body {
  width: 1080px;
  height: 1350px;
  font-family: 'DM Sans', system-ui, sans-serif;
  background: var(--bg);
  color: var(--fg);
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
}

.slide {
  width: 1080px;
  height: 1350px;
  padding: 100px 80px;
  display: flex;
  flex-direction: column;
  position: relative;
  overflow: hidden;
}

/* ── Subtle paper-grain texture ── */

.slide::after {
  content: '';
  position: absolute;
  inset: 0;
  background-image: radial-gradient(var(--dot-color) 1px, transparent 1px);
  background-size: 28px 28px;
  opacity: 0.45;
  z-index: 0;
  pointer-events: none;
}

.slide > * {
  position: relative;
  z-index: 1;
}

/* ── Slide counter — top right, small monospaced ── */

.slide-number {
  position: absolute;
  top: 56px;
  right: 80px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
  letter-spacing: 0.18em;
  text-transform: uppercase;
  z-index: 2;
}

/* ── Brand tag — bottom left ── */

.brand-tag {
  position: absolute;
  bottom: 56px;
  left: 80px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
  letter-spacing: 0.12em;
  text-transform: uppercase;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}

/* ── Progress bar — bottom, accent fill based on n/total ── */

.progress-bar {
  position: absolute;
  bottom: 40px;
  left: 80px;
  right: 80px;
  height: 2px;
  background: var(--border);
  z-index: 2;
  overflow: hidden;
}

.progress-bar > span {
  display: block;
  height: 100%;
  width: calc(var(--n, 1) / var(--total, 5) * 100%);
  background: var(--accent);
}

/* ── Swipe cue — right edge, animated arrow nudge ── */

.swipe-cue {
  position: absolute;
  right: 64px;
  bottom: 78px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 11px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.2em;
  text-transform: uppercase;
}

.swipe-cue .swipe-arrow {
  font-size: 18px;
  font-weight: 400;
  animation: swipe-nudge 1.6s cubic-bezier(0.32, 0.72, 0, 1) infinite;
}

@keyframes swipe-nudge {
  0%, 100% { transform: translateX(0); opacity: 0.7; }
  50%      { transform: translateX(6px); opacity: 1; }
}

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 1: numbered_tip — Editorial number + title + body
   - Left-aligned vertical flow (F-pattern)
   - Massive italic serif number (NO gradient), solid accent
   - No card box; thin accent rule separates number from title
   - Mono step tag as eyebrow
   ══════════════════════════════════════════════════════════════════════ */

.layout-numbered_tip {
  justify-content: center;
  padding-top: 120px;
  padding-bottom: 140px;
}

.layout-numbered_tip .step-tag {
  font-family: 'JetBrains Mono', monospace;
  font-size: 14px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.18em;
  text-transform: uppercase;
  margin-bottom: 28px;
}

.layout-numbered_tip .number {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 144;
  font-size: 240px;
  font-weight: 400;
  font-style: italic;
  line-height: 0.82;
  letter-spacing: -0.045em;
  color: var(--accent);
  margin-left: -14px;
}

.layout-numbered_tip .title {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 60px;
  font-weight: 500;
  line-height: 1.08;
  letter-spacing: -0.025em;
  margin-top: 36px;
  max-width: 820px;
}

.layout-numbered_tip .body {
  font-family: 'DM Sans', sans-serif;
  font-size: 27px;
  font-weight: 400;
  line-height: 1.55;
  color: var(--text-muted);
  max-width: 720px;
  margin-top: 28px;
}

/* Signature: thin accent rule under number area */
.layout-numbered_tip::before {
  content: '';
  position: absolute;
  left: 72px;
  top: calc(50% - 60px);
  width: 56px;
  height: 1px;
  background: var(--accent);
}

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 2: quote — Editorial pull-quote
   - Thin rule + oversized italic serif body (NO giant quote mark)
   - Source as small caps monospace
   ══════════════════════════════════════════════════════════════════════ */

.layout-quote {
  justify-content: center;
  padding-top: 140px;
  padding-bottom: 140px;
}

.layout-quote .quote-eyebrow {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.2em;
  text-transform: uppercase;
}

.layout-quote .quote-rule {
  width: 64px;
  height: 1px;
  background: var(--accent);
  margin: 24px 0 40px;
}

.layout-quote .quote-text {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 144;
  font-size: 64px;
  font-weight: 400;
  font-style: italic;
  line-height: 1.18;
  letter-spacing: -0.025em;
  max-width: 880px;
  color: var(--fg);
}

.layout-quote .quote-source {
  font-family: 'JetBrains Mono', monospace;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-muted);
  letter-spacing: 0.12em;
  text-transform: uppercase;
  margin-top: 36px;
}

.layout-quote .quote-source::before {
  content: '— ';
  color: var(--accent);
}

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 3: checklist — Rule-separated numbered list
   - Items separated by thin horizontal rules (NO cards)
   - Each item-num is a small monospace tag
   - First and last items get top/bottom border rules
   ══════════════════════════════════════════════════════════════════════ */

.layout-checklist {
  justify-content: flex-start;
  padding-top: 130px;
  padding-bottom: 140px;
}

.layout-checklist .checklist-eyebrow {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.2em;
  text-transform: uppercase;
  margin-bottom: 18px;
}

.layout-checklist .checklist-title {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 50px;
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.025em;
  max-width: 820px;
}

.layout-checklist .items {
  list-style: none;
  margin-top: 48px;
  display: flex;
  flex-direction: column;
}

.layout-checklist .item {
  display: flex;
  align-items: flex-start;
  gap: 28px;
  padding: 28px 0;
  border-top: 1px solid var(--border);
}

.layout-checklist .item:last-child {
  border-bottom: 1px solid var(--border);
}

.layout-checklist .item-num {
  flex-shrink: 0;
  font-family: 'JetBrains Mono', monospace;
  font-size: 14px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.1em;
  padding-top: 10px;
  min-width: 36px;
}

.layout-checklist .item-content {
  flex: 1;
}

.layout-checklist .item-title {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 32px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.015em;
}

.layout-checklist .item-desc {
  font-family: 'DM Sans', sans-serif;
  font-size: 22px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--text-muted);
  margin-top: 8px;
  max-width: 680px;
}

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 4: stat_highlight — Institutional hero stat
   - Left-aligned for editorial tension (NOT centered)
   - Solid text stat (NO gradient, NO ghost bg)
   - Vertical accent rule on left edge
   ══════════════════════════════════════════════════════════════════════ */

.layout-stat_highlight {
  justify-content: center;
  padding-top: 130px;
  padding-bottom: 140px;
}

.layout-stat_highlight .stat-context {
  font-family: 'JetBrains Mono', monospace;
  font-size: 14px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.18em;
  text-transform: uppercase;
  margin-bottom: 32px;
}

.layout-stat_highlight .stat-value {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 144;
  font-size: 320px;
  font-weight: 500;
  line-height: 0.82;
  letter-spacing: -0.06em;
  color: var(--fg);
  margin-left: -16px;
}

.layout-stat_highlight .stat-label {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 40px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.02em;
  max-width: 760px;
  margin-top: 28px;
}

.layout-stat_highlight .stat-detail {
  font-family: 'DM Sans', sans-serif;
  font-size: 24px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--text-muted);
  max-width: 680px;
  margin-top: 20px;
}

/* Signature: vertical accent rule along left content edge */
.layout-stat_highlight::before {
  content: '';
  position: absolute;
  left: 72px;
  top: 200px;
  bottom: 200px;
  width: 2px;
  background: var(--accent);
}

/* Pull content right of the rule */
.layout-stat_highlight .stat-context,
.layout-stat_highlight .stat-value,
.layout-stat_highlight .stat-label,
.layout-stat_highlight .stat-detail {
  margin-left: 56px;
}

.layout-stat_highlight .stat-value {
  margin-left: 40px;
}

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 5: comparison — Editorial split with semantic tokens
   - CSS grid: 1fr 1px 1fr (columns + thin divider)
   - Semantic color tokens: --negative-fg/--negative-bar / --positive-fg/--positive-bar
   - NO hardcoded colors — all from color system
   ══════════════════════════════════════════════════════════════════════ */

.layout-comparison {
  justify-content: flex-start;
  padding-top: 130px;
  padding-bottom: 140px;
}

.layout-comparison .comparison-eyebrow {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.2em;
  text-transform: uppercase;
  margin-bottom: 18px;
}

.layout-comparison .comparison-title {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 48px;
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.025em;
}

.layout-comparison .columns {
  display: grid;
  grid-template-columns: 1fr 1px 1fr;
  gap: 36px;
  margin-top: 52px;
  flex: 1;
  align-items: stretch;
}

.layout-comparison .col-divider {
  background: var(--border);
  width: 1px;
}

.layout-comparison .col {
  padding: 0;
  display: flex;
  flex-direction: column;
}

.layout-comparison .col-label {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.16em;
  margin-bottom: 28px;
}

.layout-comparison .col-label-negative { color: var(--negative-fg); }
.layout-comparison .col-label-positive { color: var(--positive-fg); }

.layout-comparison .col-items {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.layout-comparison .col-item {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 72;
  font-size: 28px;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: -0.015em;
  display: flex;
  align-items: baseline;
  gap: 14px;
}

.layout-comparison .col-item.muted {
  color: var(--text-muted);
  font-weight: 400;
}

.layout-comparison .col-bullet {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
  align-self: center;
}

.col-left .col-bullet { background: var(--negative-bar); }
.col-right .col-bullet { background: var(--positive-bar); }

/* ══════════════════════════════════════════════════════════════════════
   LAYOUT 6: closing — Editorial CTA
   - Closing mark as italic serif glyph (NO ring, NO shadow)
   - CTAs as flat pills: one solid accent + one outlined
   ══════════════════════════════════════════════════════════════════════ */

.layout-closing {
  justify-content: center;
  padding-top: 130px;
  padding-bottom: 140px;
}

.layout-closing .closing-eyebrow {
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--accent);
  letter-spacing: 0.2em;
  text-transform: uppercase;
  margin-bottom: 28px;
}

.layout-closing .closing-mark {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 144;
  font-size: 140px;
  font-weight: 400;
  font-style: italic;
  line-height: 0.9;
  color: var(--accent);
  margin-left: -10px;
  margin-bottom: 28px;
}

.layout-closing .cta-title {
  font-family: 'Fraunces', serif;
  font-variation-settings: "opsz" 144;
  font-size: 80px;
  font-weight: 500;
  line-height: 1.0;
  letter-spacing: -0.035em;
  max-width: 880px;
}

.layout-closing .cta-subtitle {
  font-family: 'DM Sans', sans-serif;
  font-size: 27px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--text-muted);
  max-width: 700px;
  margin-top: 28px;
}

.layout-closing .cta-actions {
  display: flex;
  gap: 14px;
  margin-top: 56px;
  flex-wrap: wrap;
}

.layout-closing .cta-badge {
  font-family: 'DM Sans', sans-serif;
  font-size: 19px;
  font-weight: 600;
  padding: 16px 28px;
  border-radius: 100px;
  letter-spacing: -0.005em;
}

.layout-closing .cta-badge.primary {
  background: var(--accent);
  color: var(--bg);
}

.layout-closing .cta-badge.secondary {
  background: transparent;
  color: var(--fg);
  border: 1px solid var(--border);
}
"""


def _resolve_colors(palette: list[str], slide_colors: dict | None = None) -> dict:
    """Resolve CSS color variables from palette.

    Design: FLAT single-accent system. NO gradient pairs, NO dual-accent.
    Palette: [accent, accent2, text_fg, bg]
    accent2 is used only for secondary color in comparison.

    Returns dict of CSS var → hex value.
    """
    p = palette or ["#B91C1C", "#57534E", "#1C1917", "#F5F0E8"]
    sc = slide_colors or {}

    # Base colors
    accent = sc.get("accent", p[0])
    accent2 = sc.get("accent2", p[1] if len(p) > 1 else p[0])
    fg = sc.get("fg", p[2] if len(p) > 2 else "#1c1917")
    bg = sc.get("bg", p[3] if len(p) > 3 else "#fafafa")

    def _hex_to_rgb(h):
        h = h.lstrip('#')
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    def _rgb_to_hex(r, g, b):
        return f"#{r:02x}{g:02x}{b:02x}"

    def _mix(bg_hex, accent_hex, ratio):
        br, bg_, bb = _hex_to_rgb(bg_hex)
        ar, ag, ab = _hex_to_rgb(accent_hex)
        return _rgb_to_hex(
            int(br * (1 - ratio) + ar * ratio),
            int(bg_ * (1 - ratio) + ag * ratio),
            int(bb * (1 - ratio) + ab * ratio)
        )

    return {
        "--accent": accent,
        "--accent2": accent2,
        "--fg": fg,
        "--bg": bg,
        "--text-muted": _mix(bg, fg, 0.58),
        "--muted": _mix(bg, fg, 0.55),
        "--border": _mix(bg, fg, 0.18),
        "--accent-soft": _mix(bg, accent, 0.10),
        "--accent-line": _mix(bg, accent, 0.30),
        "--tag-bg": _mix(bg, accent, 0.08),
        "--tag-border": _mix(bg, accent, 0.22),
        "--dot-color": _mix(bg, fg, 0.10),
        "--negative-fg": _mix(bg, fg, 0.55),
        "--negative-bar": _mix(bg, fg, 0.30),
        "--positive-fg": accent,
        "--positive-bar": accent,
    }


def _css_vars(colors: dict) -> str:
    """Generate CSS :root variables string."""
    lines = [f"  {k}: {v};" for k, v in colors.items()]
    return ":root {\n" + "\n".join(lines) + "\n}"


def _slide_number_html(n: int, total: int) -> str:
    """Small slide number indicator (top-right)."""
    n_int = int(n) if isinstance(n, (int, float)) else 0
    total_int = int(total) if isinstance(total, (int, float)) else 0
    return f'<div class="slide-number">{n_int:02d} / {total_int:02d}</div>'


def _progress_bar_html(n: int, total: int) -> str:
    """Progress bar (bottom)."""
    n_int = int(n) if isinstance(n, (int, float)) else 0
    total_int = int(total) if isinstance(total, (int, float)) else 0
    return f'<div class="progress-bar" style="--n:{n_int}; --total:{total_int};"><span></span></div>'


def _swipe_cue_html() -> str:
    """Swipe cue (right edge), animated."""
    return '<div class="swipe-cue" aria-hidden="true"><span>Swipe</span><span class="swipe-arrow">→</span></div>'


def _brand_html(topic: str) -> str:
    """Small brand tag (bottom-left)."""
    words = topic.split()[:3]
    brand = " ".join(words)
    return f'<div class="brand-tag"><span class="brand-dot"></span>{brand}</div>'


# ─── Layout generators ──────────────────────────────────────────────────

def _layout_numbered_tip(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    number = slide.get("number") or str(n)
    title = slide.get("title", "")
    body = slide.get("body", "")

    return f"""
    <div class="slide layout-numbered_tip">
      {_slide_number_html(n, total)}
      <div class="step-tag">Step {number}</div>
      <div class="number">{number}</div>
      <h2 class="title">{title}</h2>
      <p class="body">{body}</p>
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
      {_swipe_cue_html()}
    </div>"""


def _layout_quote(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    quote = slide.get("body") or slide.get("title", "")
    source = slide.get("source") or slide.get("subtitle", "")

    return f"""
    <div class="slide layout-quote">
      {_slide_number_html(n, total)}
      <div class="quote-eyebrow">&ldquo;&rdquo; Kutipan</div>
      <div class="quote-rule"></div>
      <p class="quote-text">{quote}</p>
      {f'<div class="quote-source">{source}</div>' if source else ''}
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
      {_swipe_cue_html()}
    </div>"""


def _layout_checklist(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    title = slide.get("title", "")
    items = slide.get("items", [])

    items_html = ""
    for i, item in enumerate(items, 1):
        items_html += f"""
        <li class="item">
          <span class="item-num">{i:02d}</span>
          <div class="item-content">
            <div class="item-title">{item.get('title', '')}</div>
            {f'<div class="item-desc">{item.get("desc", "")}</div>' if item.get('desc') else ''}
          </div>
        </li>"""

    return f"""
    <div class="slide layout-checklist">
      {_slide_number_html(n, total)}
      <div class="checklist-eyebrow">Checklist</div>
      <h2 class="checklist-title">{title}</h2>
      <ol class="items">
        {items_html}
      </ol>
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
      {_swipe_cue_html()}
    </div>"""


def _layout_stat_highlight(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    context = slide.get("subtitle") or slide.get("context", "")
    value = slide.get("stat_value") or slide.get("value", "")
    label = slide.get("title") or slide.get("label", "")
    detail = slide.get("body") or slide.get("detail", "")

    return f"""
    <div class="slide layout-stat_highlight">
      {_slide_number_html(n, total)}
      {f'<div class="stat-context">{context}</div>' if context else ''}
      <div class="stat-value">{value}</div>
      <h2 class="stat-label">{label}</h2>
      {f'<p class="stat-detail">{detail}</p>' if detail else ''}
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
      {_swipe_cue_html()}
    </div>"""


def _layout_comparison(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    title = slide.get("title", "")
    left_label = slide.get("left_label", "Before")
    right_label = slide.get("right_label", "After")
    left_items = slide.get("left_items", [])
    right_items = slide.get("right_items", [])

    left_html = "".join(
        f'<li class="col-item{" muted" if not it.get("bold") else ""}"><span class="col-bullet"></span>{it.get("text", "")}</li>'
        for it in left_items
    )
    right_html = "".join(
        f'<li class="col-item{" muted" if not it.get("bold") else ""}"><span class="col-bullet"></span>{it.get("text", "")}</li>'
        for it in right_items
    )

    return f"""
    <div class="slide layout-comparison">
      {_slide_number_html(n, total)}
      <div class="comparison-eyebrow">Perbandingan</div>
      <h2 class="comparison-title">{title}</h2>
      <div class="columns">
        <div class="col col-left">
          <div class="col-label col-label-negative">{left_label}</div>
          <ul class="col-items">{left_html}</ul>
        </div>
        <div class="col-divider"></div>
        <div class="col col-right">
          <div class="col-label col-label-positive">{right_label}</div>
          <ul class="col-items">{right_html}</ul>
        </div>
      </div>
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
      {_swipe_cue_html()}
    </div>"""


def _layout_closing(slide: dict, total: int, topic: str) -> str:
    n = slide.get("n", 0)
    icon = slide.get("icon") or "↗"
    title = slide.get("title", "Simpan Post Ini")
    subtitle = slide.get("body") or slide.get("subtitle", "")

    return f"""
    <div class="slide layout-closing">
      {_slide_number_html(n, total)}
      <div class="closing-eyebrow">Penutup</div>
      <div class="closing-mark">{icon}</div>
      <h2 class="cta-title">{title}</h2>
      {f'<p class="cta-subtitle">{subtitle}</p>' if subtitle else ''}
      <div class="cta-actions">
        <span class="cta-badge primary">Simpan post ini</span>
        <span class="cta-badge secondary">Follow untuk lanjutan</span>
      </div>
      {_brand_html(topic)}
      {_progress_bar_html(n, total)}
    </div>"""


LAYOUT_DISPATCH = {
    "numbered_tip": _layout_numbered_tip,
    "quote": _layout_quote,
    "checklist": _layout_checklist,
    "stat_highlight": _layout_stat_highlight,
    "comparison": _layout_comparison,
    "closing": _layout_closing,
}


def render_slide_html(slide: dict, config: dict) -> str:
    """Generate complete HTML document for a single content slide.

    Returns: full HTML string ready for Playwright screenshot.
    """
    palette = config.get("color_palette", [])
    if isinstance(palette, str):
        palette = json.loads(palette)

    colors = _resolve_colors(palette, slide.get("colors"))
    topic = config.get("topic", "")
    total = len(config.get("slides", []))

    layout = slide.get("layout", "numbered_tip")
    generator = LAYOUT_DISPATCH.get(layout, _layout_numbered_tip)
    slide_html = generator(slide, total, topic)

    return f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  {_FONT_LINK}
  <style>
  {_css_vars(colors)}
  {_BASE_CSS}
  </style>
</head>
<body>
{slide_html}
</body>
</html>"""


def render_to_jpeg(html: str, quality: int = 92) -> bytes:
    """Render HTML to JPEG bytes using Playwright headless Chromium.

    Dimensions: 1080×1350 (4:5 vertical, Instagram/TikTok carousel format).
    Quality: JPEG quality (85-95 recommended for social media).

    Returns: JPEG image bytes.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": SLIDE_W, "height": SLIDE_H},
            device_scale_factor=1,  # 1080×1350 native (Repliz max 1080×1920)
        )
        page = context.new_page()
        page.set_content(html, wait_until="networkidle")

        # Wait for fonts to load
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(500)  # extra safety for font rendering

        img_bytes = page.screenshot(
            type="jpeg",
            quality=quality,
            clip={"x": 0, "y": 0, "width": SLIDE_W, "height": SLIDE_H},
        )

        browser.close()
        return img_bytes


def render_content_slide(slide: dict, config: dict) -> bytes:
    """High-level: render a content slide to JPEG bytes.

    This is the main entry point for the worker.
    """
    html = render_slide_html(slide, config)
    return render_to_jpeg(html)


def render_cover_with_image(image_bytes: bytes, slide: dict, config: dict) -> bytes:
    """Composite AI cover image as background + overlay full hook text.

    This replaces the old approach of asking Gemini to render text in the image.
    Instead:
    1. AI generates illustration only (no text)
    2. We overlay the full viral hook in editorial typography via Playwright

    Args:
        image_bytes: AI-generated cover image (JPEG/PNG)
        slide: slide dict with overlay_text, overlay_subtitle, title, subtitle
        config: full carousel config (color palette, visual style)

    Returns: JPEG bytes (1080×1350)
    """
    import base64

    # Get colors from config (same palette system as content slides)
    palette = config.get("color_palette", [])
    if isinstance(palette, str):
        palette = json.loads(palette)
    colors = _resolve_colors(palette, slide.get("colors"))
    accent = colors.get("--accent", "#8B0000")

    # Encode image as base64 data URL
    img_b64 = base64.b64encode(image_bytes).decode()
    # Detect content type
    ct = "image/png" if image_bytes[:4] == b'\x89PNG' else "image/jpeg"
    img_data_url = f"data:{ct};base64,{img_b64}"

    # Get hook text (use overlay_text or fallback to title)
    hook_text = slide.get("overlay_text") or slide.get("title") or ""
    subtitle = slide.get("overlay_subtitle") or slide.get("subtitle") or ""

    html = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
{_FONT_LINK}
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}

body {{
  width: 1080px;
  height: 1350px;
  overflow: hidden;
  position: relative;
  font-family: 'DM Sans', system-ui, sans-serif;
}}

/* AI-generated illustration as full background */
.bg-image {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  z-index: 1;
}}

/* Gradient overlay for text legibility — dark at bottom */
.overlay {{
  position: absolute;
  inset: 0;
  z-index: 2;
  background: linear-gradient(
    to bottom,
    rgba(0,0,0,0.15) 0%,
    rgba(0,0,0,0.05) 35%,
    rgba(0,0,0,0.35) 60%,
    rgba(0,0,0,0.85) 100%
  );
}}

/* Content layer */
.content {{
  position: absolute;
  inset: 0;
  z-index: 20;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 80px 70px 90px;
}}

/* Brand tag — top left */
.brand {{
  position: absolute;
  top: 50px;
  left: 70px;
  z-index: 21;
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.3em;
  text-transform: uppercase;
  color: rgba(255,255,255,0.7);
}}

/* Accent line above hook */
.accent-line {{
  width: 56px;
  height: 4px;
  background: {accent};
  margin-bottom: 28px;
  border-radius: 2px;
}}

/* Hook text — full viral hook, large editorial serif */
.hook {{
  font-family: 'Fraunces', Georgia, serif;
  font-optical-sizing: auto;
  font-variation-settings: "opsz" 144;
  font-weight: 500;
  font-size: 64px;
  line-height: 1.12;
  letter-spacing: -0.02em;
  color: #ffffff;
  margin-bottom: 24px;
  text-wrap: balance;
}}

/* Subtitle — curiosity line */
.subtitle {{
  font-family: 'DM Sans', sans-serif;
  font-size: 22px;
  font-weight: 400;
  line-height: 1.45;
  color: rgba(255,255,255,0.82);
  max-width: 820px;
  text-wrap: pretty;
}}

/* Swipe cue — bottom right */
.swipe-cue {{
  position: absolute;
  bottom: 90px;
  right: 70px;
  z-index: 22;
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.2em;
  text-transform: uppercase;
  color: rgba(255,255,255,0.55);
}}
.swipe-cue .arrow {{
  font-size: 16px;
  animation: nudge 1.8s ease-in-out infinite;
}}
@keyframes nudge {{
  0%, 100% {{ transform: translateX(0); opacity: 0.55; }}
  50% {{ transform: translateX(4px); opacity: 1; }}
}}
</style>
</head>
<body>
  <img class="bg-image" src="{img_data_url}" alt="cover">
  <div class="overlay"></div>

  <div class="brand">CAROUSEL</div>

  <div class="content">
    <div class="accent-line"></div>
    <div class="hook">{hook_text}</div>
    <div class="subtitle">{subtitle}</div>
  </div>

  <div class="swipe-cue">
    Swipe <span class="arrow">→</span>
  </div>
</body>
</html>"""

    return render_to_jpeg(html)

