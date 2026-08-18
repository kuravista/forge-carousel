"""Carousel Forge — Viral-optimized carousel config generation.

Four-phase LLM pipeline via OpenRouter (DeepSeek-V3):
  Phase 0: Web Research — search for real data, stats, and expert opinions
  Phase 1: Hook Analysis — generate 10 hooks, score each, pick best viral angle
  Phase 2: Carousel Generation — build emotional arc with swipe loops using selected hook
  Phase 3: Validation — check viral scores, regenerate if below threshold (max 2 retries)

Cost: ~$0.004 per carousel (2 LLM calls × DeepSeek-V3 + free DDG search).
"""
import json
import os
import urllib.request

# ─── Viral Framework Constants ───────────────────────────────────────────

GENERIC_LANGUAGE_BLACKLIST = [
    "penting untuk diketahui",
    "berikut beberapa",
    "dalam artikel ini",
    "ada beberapa cara",
    "salah satu faktor",
    "penting untuk memahami",
    "perlu diperhatikan",
    "tidak dapat dipungkiri",
    "sebagai berikut",
    "oleh karena itu",
    "tidak kalah penting",
    "perlu kita ketahui",
    "hal yang perlu",
    "pada kesempatan kali ini",
    "yuk simak",
    "simak ulasan",
    "tentunya",
]

HOOK_TYPES = ["curiosity", "contrarian", "identity", "fear", "prediction"]

# Emotional arc per slide count — adaptive structure
EMOTIONAL_ARCS = {
    3:  ["hook", "hidden_truth", "discussion_cta"],
    4:  ["hook", "problem", "reframe", "discussion_cta"],
    5:  ["hook", "curiosity", "problem", "reframe", "discussion_cta"],
    6:  ["hook", "curiosity", "problem", "escalation", "reframe", "discussion_cta"],
    7:  ["hook", "curiosity", "problem", "escalation", "hidden_truth", "reframe", "discussion_cta"],
    8:  ["hook", "curiosity", "problem", "escalation", "hidden_truth", "reframe", "actionable", "discussion_cta"],
    9:  ["hook", "curiosity", "problem", "escalation", "hidden_truth", "pattern_interrupt", "reframe", "actionable", "discussion_cta"],
    10: ["hook", "curiosity", "problem", "escalation", "hidden_truth", "pattern_interrupt", "reframe", "actionable", "conclusion", "discussion_cta"],
}

# ─── Phase 0: Web Research ──────────────────────────────────────────────

def _research_topic(topic: str) -> str:
    """Search the web for real data, statistics, and expert opinions on the topic.
    
    Uses DuckDuckGo (free, no API key). Returns a formatted research brief
    that gets injected into Phase 1 and Phase 2 prompts.
    
    Returns: formatted research context string, or empty string if search fails.
    """
    print(f"  Phase 0: Researching topic for real data...")
    
    try:
        from ddgs import DDGS
    except ImportError:
        print("  Phase 0: ddgs not installed, skipping research")
        return ""
    
    # Search in both Indonesian and English for richer results
    queries = [
        f"{topic} fakta studi data",
        f"{topic} psychology research study statistics",
    ]
    
    all_results = []
    try:
        with DDGS() as ddgs:
            for q in queries:
                results = list(ddgs.text(q, max_results=5))
                for r in results:
                    title = r.get("title", "")
                    body = r.get("body", "")
                    href = r.get("href", "")
                    if title and body:
                        all_results.append(f"• {title}\n  {body}")
    except Exception as e:
        print(f"  Phase 0: Search failed ({e}), continuing without research")
        return ""
    
    if not all_results:
        print("  Phase 0: No results found, continuing without research")
        return ""
    
    # Deduplicate by title similarity
    seen = set()
    unique = []
    for r in all_results:
        key = r[:60].lower()
        if key not in seen:
            seen.add(key)
            unique.append(r)
    
    brief = "\n".join(unique[:10])  # Top 10 unique results
    print(f"  Phase 0: ✓ Found {len(unique[:10])} research snippets")
    return brief


# ─── Phase 1: Hook Analysis & Angle Selection ────────────────────────────

HOOK_ANALYSIS_PROMPT = """You are a viral content strategist specializing in educational social media (Instagram/TikTok carousels).

Your job: analyze a topic and find the MOST viral angle possible.

{research_context}

STEP 1 — Audience Belief Map
Identify 3-5 common beliefs your target audience holds about this topic.

STEP 2 — Contrarian Angle Hunt
For each belief, find the OPPOSITE or a SURPRISING twist that challenges it.
Viral content comes from: Surprise, Contrarian takes, Hidden truths, Conflict.
NOT from information.
USE the research data above to find REAL contrarian angles backed by data/studies.

STEP 3 — Generate 10 Hooks
Create 10 different hooks. Each hook must be one of these types:
- curiosity: makes reader NEED to know the answer
- contrarian: goes against what everyone believes
- identity: targets WHO the reader is ("If you're a parent who...")
- fear: highlights a consequence they didn't see coming
- prediction: makes a bold claim about the future

STEP 4 — Score Each Hook
For every hook, score:
- curiosity: 0-10 (how badly do they NEED to swipe?)
- emotion: 0-10 (how intensely does it make them FEEL something?)
- shareability: 0-10 (would they tag someone or send this to a friend?)

STEP 5 — Select the Best Hook
Pick the hook with the highest combined score (curiosity + emotion + shareability).
This becomes the carousel's opening slide.

OUTPUT FORMAT — return ONLY valid JSON:
{{
  "topic_analysis": {{
    "common_beliefs": ["belief 1", "belief 2", "belief 3"],
    "contrarian_angles": ["angle 1", "angle 2", "angle 3"],
    "research_facts": ["real fact 1 from research", "real fact 2", "real fact 3"]
  }},
  "hooks": [
    {{
      "text": "hook text here",
      "type": "curiosity|contrarian|identity|fear|prediction",
      "curiosity": 8,
      "emotion": 7,
      "shareability": 9
    }}
  ],
  "selected_hook": {{
    "text": "the winning hook",
    "type": "curiosity",
    "curiosity": 9,
    "emotion": 8,
    "shareability": 9,
    "combined_score": 26
  }},
  "viral_angle": "one sentence describing why this angle is viral",
  "pattern_interrupt": "one contrarian statement for the carousel body that challenges a common assumption",
  "key_statistics": ["real stat or fact from research to use in carousel", "another real stat"]
}}

RULES:
- All hook text in Indonesian (Bahasa Indonesia)
- Hooks must be SHORT (5-12 words max)
- Hooks must be STATEMENTS, not questions (statements get more saves)
- NEVER use generic AI language (see blacklist)
- Prioritize OBSERVATIONS over theories ("Di kelas saya...", "Saya mulai melihat pola...")
- The best hooks make people say "I never thought about it that way"
- Score honestly — if a hook is weak, give it 3-4, not 8
- If research data contains real statistics or studies, USE them to make hooks more credible
- Extract real numbers/facts from research into key_statistics
"""


# ─── Phase 2: Viral Carousel Generation (hybrid_cover) ─────────────────

VIRAL_HYBRID_PROMPT = """You are a viral content strategist specializing in educational Instagram/TikTok carousels.

Generate a JSON config for a carousel using the pre-selected viral hook and angle.
Template: "hybrid_cover" — ONLY slide 0 (cover) gets an AI image prompt.
Content slides (1-N) use HTML/CSS typography layouts (NO image prompt needed).

╔══════════════════════════════════════════════════════════════╗
║  MINDSET: Don't "make a carousel." Make people unable       ║
║  to stop swiping. Every slide must create a REASON to        ║
║  see the next slide.                                         ║
╚══════════════════════════════════════════════════════════════╝

OUTPUT RULES:
- Return ONLY valid JSON, no markdown, no explanation
- All text content in Indonesian (Bahasa Indonesia)
- Cover image prompt in ENGLISH (for Gemini)
- Choose the best layout type for each content slide

EMOTIONAL ARC (follow this strictly based on slide count):
{emotional_arc}

Each emotional beat maps to a layout:
- hook: numbered_tip (as opening statement)
- curiosity: numbered_tip (creates open loop)
- problem: checklist or numbered_tip (lists what's wrong)
- escalation: comparison (shows the gap / before-after)
- hidden_truth: quote (powerful standalone statement)
- pattern_interrupt: stat_highlight (shocking number/data)
- reframe: numbered_tip (new perspective)
- actionable: checklist (things they can DO)
- conclusion: quote (closing thought)
- discussion_cta: closing (comment-driving CTA)

SWIPE LOOP RULES (CRITICAL):
- NEVER complete an idea in one slide
- End each slide with an open loop that makes them NEED the next slide
- Use "tapi...", "ternyata...", "inilah yang terjadi..." to bridge slides
- The reader must feel INCOMPLETE until they reach the last slide

GENERIC LANGUAGE BLACKLIST (NEVER use these phrases):
{blacklist}

INSTEAD, use observational language:
- "Di kelas saya, saya mulai melihat pola..."
- "Selama mengajar, saya perhatikan..."
- "Banyak orang tua tidak sadar..."
- "10 tahun mengajar, dan baru tahun ke-5 saya paham..."
- "Saya dulu percaya... sampai..."
- "Yang bikin saya kaget..."

Observation > Theory. Real experience > Generic advice.
The brain trusts "Saya melihat" more than "Penelitian membuktikan".

PATTERN INTERRUPT (MANDATORY):
Include at least ONE statement that contradicts what the audience assumes is true.
Example:
Topic "anak pintar" → "Anak paling pintar di kelas sering bukan yang paling sukses."
This creates a "wait, what?" moment that drives saves and shares.

SHARE TRIGGER (MANDATORY):
At least one slide must contain a sentence that makes readers want to send it to someone.
Examples:
- "Tag orang tua yang selalu menyalahkan gadget."
- "Sebagian orang tua perlu membaca ini."
- "Forward ini ke teman yang masih percaya mitos ini."

CTA RULES (NOT follow/save/share — those are WEAK):
CTA must provoke OPINION and drive COMMENTS.
Examples:
- "Setuju atau tidak?"
- "Guru lain melihat hal yang sama?"
- "Orang tua bagaimana pendapatnya?"
- "Apakah saya terlalu keras?"
- "Siapa yang pernah mengalami ini?"
- "Debat: siapa yang benar?"

CONTENT RULES:
- Don't teach what the audience already knows
- Find what makes them say "Saya belum pernah memikirkan itu"
- The most saved content CHANGES how someone sees a problem
- Each content slide must have DIFFERENT information (no repetition)
- NEVER fabricate statistics, studies, or research citations
- If REAL statistics are provided in the research data, use them with proper attribution
- If no real data is available, use observational language ("Saya melihat...", "Dari pengalaman...") instead of fake numbers
- "Menurut studi..." must only appear if a real study was found in research

VIRAL SCORING (self-assess before output):
Rate your own carousel:
{{
  "curiosity": 8,      // 0-10: will they NEED to keep swiping?
  "emotion": 7,         // 0-10: does it make them FEEL something?
  "shareability": 9,   // 0-10: would they tag someone?
  "controversy": 6,     // 0-10: does it provoke debate?
  "observation_score": 8  // 0-10: does it feel like REAL experience?
}}
If curiosity < 7 or shareability < 7, REWRITE the hook and weak slides before outputting.

SCHEMA:
{{
  "topic": "string",
  "caption": "Instagram caption in Indonesian (100-200 words, include 3-5 relevant hashtags)",
  "visual_style": "short style name",
  "color_palette": ["accent_color", "secondary_color", "text_dark", "bg_light"],
  "viral_score": {{
    "curiosity": 0-10,
    "emotion": 0-10,
    "shareability": 0-10,
    "controversy": 0-10,
    "observation_score": 0-10
  }},
  "emotional_arc": ["list of emotional beats used"],
  "slides": [
    {{
      "n": 0,
      "type": "cover",
      "layout": "cover",
      "title": "HOOK TEXT (the selected viral hook)",
      "subtitle": "Supporting curiosity line (makes them swipe to slide 2)",
      "overlay_text": "FULL viral hook text — exact same as title",
      "overlay_subtitle": "curiosity subtitle — exact same as subtitle",
      "image_prompt": "DETAILED English illustration prompt — NO TEXT in image, just artwork/background"
    }},
    {{
      "n": 1,
      "type": "point|data|quote|comparison",
      "layout": "numbered_tip|quote|checklist|stat_highlight|comparison",
      "emotional_beat": "curiosity|problem|escalation|hidden_truth|reframe|actionable|conclusion|pattern_interrupt",
      "title": "Slide title (Indonesian)",
      "body": "Main text content (Indonesian, 1-3 sentences)",
      "open_loop": "bridge sentence that makes them want the next slide"
    }},
    {{
      "n": "PLACEHOLDER_LAST_SLIDE_NUM (use INTEGER slide_count-1 here, NOT a string)",
      "type": "cta",
      "layout": "closing",
      "emotional_beat": "discussion_cta",
      "title": "OPINION-DRIVING CTA question",
      "body": "Optional supporting text",
      "icon": "single emoji or symbol"
    }}
  ]
}}

LAYOUT TYPES (choose best per content slide):

1. "numbered_tip" — Big number + title + description
   Fields: number (string), title, body

2. "quote" — Large centered quote (perfect for hidden_truth, reframe, conclusion)
   Fields: body (the quote text), source (optional)

3. "checklist" — Title + list of items with checkmarks (perfect for problem, actionable)
   Fields: title, items: [{{title, desc}}]

4. "stat_highlight" — Huge number/percentage centered (perfect for pattern_interrupt, escalation)
   Fields: subtitle, stat_value (e.g. "87%"), title, body

5. "comparison" — Side-by-side (perfect for escalation)
   Fields: title, left_label, right_label, left_items: [{{text, bold?}}], right_items: [{{text, bold?}}]

6. "closing" — CTA + comment trigger
   Fields: title (opinion question), body, icon (→, ★, ✓, ❤)

COLOR PALETTE:
- Exactly 4 colors: [accent, secondary, dark_text, light_bg]
- Accent: vibrant (numbers, dots, lines)
- Dark text: near-black (#1a1a2e, #0f172a, #0f172a)
- Light bg: off-white (#fafafa, #f8f9fa)
- Good contrast is NON-NEGOTIABLE

COVER IMAGE PROMPT (slide 0 only):
- Full English prompt for an ILLUSTRATION/ARTWORK ONLY
- Subject, environment, style, color palette, "vertical 4:5 composition"
- DO NOT include any text in the image — text will be overlaid separately
- The "overlay_text" field should contain the FULL viral hook text (the exact hook)
- The "overlay_subtitle" field should contain the subtitle/curiosity line
- Generate a clean, atmospheric background that complements (not competes with) text overlay
- Leave visual breathing room at top or bottom for text placement
"""

VIRAL_HYBRID_USER_PROMPT = """Topic: "{topic}"
Selected Hook: "{hook}"
Hook Type: {hook_type}
Hook Scores — Curiosity: {curiosity}/10, Emotion: {emotion}/10, Shareability: {shareability}/10
Viral Angle: {viral_angle}
Pattern Interrupt: {pattern_interrupt}
Number of slides: {slide_count}

Generate the complete carousel config using the hook and angle above. Follow the emotional arc strictly. Every slide must have an open loop (except the last). Include a pattern interrupt, share trigger, and opinion-driving CTA.
"""


# ─── Phase 2b: Viral Carousel Generation (ai_illustrated) ───────────────

VIRAL_ILLUSTRATED_PROMPT = """You are a viral content strategist specializing in educational Instagram/TikTok carousels.

Generate a JSON config for a carousel using the pre-selected viral hook and angle.
Template: "ai_illustrated" — ALL slides get AI image prompts (for Gemini).

╔══════════════════════════════════════════════════════════════╗
║  MINDSET: Don't "make a carousel." Make people unable       ║
║  to stop swiping. Every slide must create a REASON to        ║
║  see the next slide.                                         ║
╚══════════════════════════════════════════════════════════════╝

OUTPUT RULES:
- Return ONLY valid JSON, no markdown, no explanation
- Carousel caption in Indonesian (Bahasa Indonesia)
- Image prompts in ENGLISH (Gemini optimized)
- All slides MUST share the same visual style and color palette

EMOTIONAL ARC: {emotional_arc}

SWIPE LOOP RULES (CRITICAL):
- NEVER complete an idea in one slide
- End each slide text with an open loop
- overlay_text = punchy, readable, short (2-6 words)
- supporting_text must hint at what's coming next

GENERIC LANGUAGE BLACKLIST: {blacklist}

PATTERN INTERRUPT (MANDATORY): at least one slide contradicts a common assumption.
SHARE TRIGGER (MANDATORY): at least one slide makes readers want to tag someone.
CTA (NOT follow/save): must provoke opinion → "Setuju atau tidak?", "Siapa yang pernah mengalami ini?"

VIRAL SCORING: self-assess curiosity, emotion, shareability, controversy (each 0-10).

SCHEMA:
{{
  "topic": "string",
  "caption": "Instagram caption in Indonesian (100-200 words with hashtags)",
  "visual_style": "named style",
  "color_palette": ["3-5 hex colors"],
  "viral_score": {{"curiosity": 0-10, "emotion": 0-10, "shareability": 0-10, "controversy": 0-10}},
  "slides": [
    {{
      "n": 0,
      "type": "cover|point|data|quote|cta",
      "emotional_beat": "hook|curiosity|problem|...",
      "overlay_text": "SHORT text (2-6 words, Indonesian, ALL CAPS)",
      "supporting_text": "1-2 sentence caption (Indonesian)",
      "image_prompt": "DETAILED English Gemini prompt with INCLUDE THIS TEXT section"
    }}
  ]
}}
"""


# ─── LLM Call Helper (multi-provider fallback) ──────────────────────────

# Provider fallback chain — tried in order until one succeeds
# Order optimized: FREE local 9router first, paid external as fallback only
_LLM_PROVIDERS = [
    {
        "name": "9router/gemini-2.5-flash",
        "url": "http://127.0.0.1:20128/v1/chat/completions",
        "model": "gc/gemini-2.5-flash",
        "key_env": "_9ROUTER_API_KEY",
        "headers": {},
        "supports_json_mode": False,
        "disable_thinking": True,  # reasoning tokens eat max_tokens → truncated JSON
    },
    {
        "name": "openrouter/deepseek",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "deepseek/deepseek-chat",
        "key_env": "OPENROUTER_API_KEY",
        "headers": {"HTTP-Referer": "https://sosmed.wuz.web.id", "X-Title": "Carousel Forge"},
        "supports_json_mode": True,
    },
    # ismail-hermes dropped — reasoning model too slow (12s, 3x tokens), not worth the cost
]

# Cache 9router key (loaded from Hermes config)
_9ROUTER_KEY_CACHE = None

def _get_9router_key() -> str:
    """Get 9router API key from Hermes config."""
    global _9ROUTER_KEY_CACHE
    if _9ROUTER_KEY_CACHE:
        return _9ROUTER_KEY_CACHE
    try:
        import yaml
        with open(os.path.expanduser("~/.hermes/config.yaml")) as f:
            cfg = yaml.safe_load(f)
        key = cfg.get("model", {}).get("api_key", "")
        if key:
            os.environ["_9ROUTER_API_KEY"] = key
            _9ROUTER_KEY_CACHE = key
            return key
    except Exception:
        pass
    return ""


def _try_llm_provider(provider: dict, system_prompt: str, user_prompt: str,
                       max_tokens: int) -> dict:
    """Try a single provider. Returns parsed JSON dict or raises."""
    api_key = os.environ.get(provider["key_env"], "")
    if provider["key_env"] == "_9ROUTER_API_KEY":
        api_key = _get_9router_key()
    if not api_key:
        raise Exception(f"{provider['name']}: no API key")

    payload = {
        "model": provider["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.8,
        "max_tokens": max_tokens * 3 if provider.get("needs_extra_tokens") else max_tokens,
        "stream": False,
    }
    if provider.get("supports_json_mode"):
        payload["response_format"] = {"type": "json_object"}

    # Disable thinking/reasoning for 9router — reasoning tokens eat max_tokens
    # budget, truncating the JSON output. We need raw content, not chain-of-thought.
    if provider.get("disable_thinking", False):
        payload["thinking"] = {"type": "disabled"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    headers.update(provider.get("headers", {}))

    req = urllib.request.Request(
        provider["url"],
        data=json.dumps(payload).encode(),
        headers=headers,
    )

    # ismail-hermes (reasoning) needs more time, others 90s is plenty
    timeout = 180 if provider.get("needs_extra_tokens") else 90
    resp = urllib.request.urlopen(req, timeout=timeout)
    result = json.loads(resp.read())
    content = result["choices"][0]["message"]["content"]
    if not content or not content.strip():
        raise Exception(f"{provider['name']}: empty response")

    tokens = result.get("usage", {}).get("total_tokens", "?")
    print(f"  LLM [{provider['name']}]: Done ({tokens} tokens)")
    return _extract_json(content)


def _extract_json(content: str) -> dict:
    """Extract and parse JSON from LLM response that may have markdown/formatting.

    Handles common LLM output quirks:
    - Markdown code blocks: ```json\\n{...}\\n```
    - Text before/after the JSON object
    - Smart quotes (curly → straight)
    """
    import re

    # Strip markdown code blocks: ```json\n...\n``` or ```\n...\n```
    md_match = re.search(r'```(?:json)?\s*\n(.*?)\n```', content, re.DOTALL)
    if md_match:
        content = md_match.group(1)

    # If not pure JSON, try to find outermost { ... }
    content = content.strip()
    if not content.startswith('{'):
        start = content.find('{')
        end = content.rfind('}')
        if start != -1 and end != -1 and end > start:
            content = content[start:end + 1]

    # Replace smart quotes with straight quotes
    content = content.replace('\u201c', '"').replace('\u201d', '"')
    content = content.replace('\u2018', "'").replace('\u2019', "'")

    return json.loads(content)


def _call_llm(system_prompt: str, user_prompt: str, max_tokens: int = 4000) -> dict:
    """Call LLM with multi-provider fallback.

    Tries each provider in order: 9router Gemini 2.5 Flash (FREE) → OpenRouter DeepSeek.
    Retries each provider up to 2x on rate-limit/JSON errors before falling back.

    Returns: parsed JSON dict.
    Raises: Exception if ALL providers fail.
    """
    import time as _time

    errors = []
    for pi, provider in enumerate(_LLM_PROVIDERS):
        for attempt in range(2):  # 2 tries per provider
            try:
                if attempt > 0:
                    _time.sleep(5)
                return _try_llm_provider(provider, system_prompt, user_prompt, max_tokens)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    errors.append(f"{provider['name']}: 429 rate limited")
                    if attempt == 0:
                        print(f"  LLM [{provider['name']}]: 429, retrying in 5s...")
                        _time.sleep(5)
                        continue
                    break  # next provider
                else:
                    errors.append(f"{provider['name']}: HTTP {e.code}")
                    break  # non-retryable, next provider
            except json.JSONDecodeError as e:
                errors.append(f"{provider['name']}: invalid JSON ({e})")
                if attempt == 0:
                    print(f"  LLM [{provider['name']}]: JSON parse error, retrying...")
                    continue
                break
            except Exception as e:
                errors.append(f"{provider['name']}: {e}")
                break  # next provider

        if pi < len(_LLM_PROVIDERS) - 1:
            print(f"  LLM [{provider['name']}] exhausted → trying {_LLM_PROVIDERS[pi+1]['name']}...")

    raise Exception(" | ".join(errors))


# ─── Phase 1: Hook Analysis ─────────────────────────────────────────────

def _analyze_hooks(topic: str, research_brief: str = "") -> dict:
    """Generate 10 hooks, score them, pick the best viral angle."""
    print(f"  Phase 1: Analyzing viral hooks for '{topic}'...")
    
    research_context = ""
    if research_brief:
        research_context = f"WEB RESEARCH DATA (use these REAL facts and statistics to ground your analysis):\n{research_brief}\n\nDo NOT fabricate statistics. If research data has real numbers, use them. If not, use observational language instead of fake stats."
    
    system = HOOK_ANALYSIS_PROMPT.format(research_context=research_context)
    user_msg = f'Topic: "{topic}"\n\nAnalyze this topic and find the most viral angle. Generate 10 hooks with scores.'
    return _call_llm(system, user_msg, max_tokens=3000)


# ─── Phase 2: Carousel Generation ──────────────────────────────────────

def _generate_hybrid_config(topic: str, slide_count: int, hook_analysis: dict,
                             research_brief: str = "") -> dict:
    """Generate hybrid_cover carousel config from hook analysis."""
    hook = hook_analysis["selected_hook"]
    arc = EMOTIONAL_ARCS.get(slide_count, EMOTIONAL_ARCS[5])
    key_stats = hook_analysis.get("key_statistics", [])

    system = VIRAL_HYBRID_PROMPT.format(
        emotional_arc=", ".join(arc),
        blacklist=json.dumps(GENERIC_LANGUAGE_BLACKLIST, ensure_ascii=False),
    )
    user = VIRAL_HYBRID_USER_PROMPT.format(
        topic=topic,
        hook=hook["text"],
        hook_type=hook["type"],
        curiosity=hook.get("curiosity", 0),
        emotion=hook.get("emotion", 0),
        shareability=hook.get("shareability", 0),
        viral_angle=hook_analysis.get("viral_angle", ""),
        pattern_interrupt=hook_analysis.get("pattern_interrupt", ""),
        slide_count=slide_count,
    )
    if key_stats:
        user += f"\n\nREAL STATISTICS FROM RESEARCH (use these in slides — do NOT fabricate other numbers):\n"
        user += "\n".join(f"- {s}" for s in key_stats)
    if research_brief:
        user += f"\n\nADDITIONAL RESEARCH CONTEXT:\n{research_brief}"

    print(f"  Phase 2: Generating carousel config ({slide_count} slides, arc: {arc})...")
    return _call_llm(system, user, max_tokens=4000)


def _generate_illustrated_config(topic: str, slide_count: int, hook_analysis: dict,
                                  research_brief: str = "") -> dict:
    """Generate ai_illustrated carousel config from hook analysis."""
    hook = hook_analysis["selected_hook"]
    arc = EMOTIONAL_ARCS.get(slide_count, EMOTIONAL_ARCS[5])
    key_stats = hook_analysis.get("key_statistics", [])

    system = VIRAL_ILLUSTRATED_PROMPT.format(
        emotional_arc=", ".join(arc),
        blacklist=json.dumps(GENERIC_LANGUAGE_BLACKLIST, ensure_ascii=False),
    )
    user = VIRAL_HYBRID_USER_PROMPT.format(
        topic=topic,
        hook=hook["text"],
        hook_type=hook["type"],
        curiosity=hook.get("curiosity", 0),
        emotion=hook.get("emotion", 0),
        shareability=hook.get("shareability", 0),
        viral_angle=hook_analysis.get("viral_angle", ""),
        pattern_interrupt=hook_analysis.get("pattern_interrupt", ""),
        slide_count=slide_count,
    )
    if key_stats:
        user += f"\n\nREAL STATISTICS FROM RESEARCH (use these in slides — do NOT fabricate other numbers):\n"
        user += "\n".join(f"- {s}" for s in key_stats)
    if research_brief:
        user += f"\n\nADDITIONAL RESEARCH CONTEXT:\n{research_brief}"

    print(f"  Phase 2: Generating illustrated carousel config ({slide_count} slides)...")
    return _call_llm(system, user, max_tokens=4000)


# ─── Phase 3: Viral Score Validation ─────────────────────────────────────

def _validate_viral_score(config: dict, iteration: int = 0) -> bool:
    """Check viral scores. Return True if good enough, False if needs regeneration."""
    scores = config.get("viral_score", {})
    curiosity = scores.get("curiosity", 0)
    shareability = scores.get("shareability", 0)

    print(f"  Phase 3: Viral scores — curiosity: {curiosity}, shareability: {shareability}")

    if curiosity >= 7 and shareability >= 7:
        print(f"  Phase 3: ✓ Scores pass threshold (≥7)")
        return True

    print(f"  Phase 3: ✗ Below threshold (need ≥7). Iteration {iteration}")
    return False


def _regenerate_with_feedback(topic: str, slide_count: int, hook_analysis: dict,
                               config: dict, template: str,
                               research_brief: str = "") -> dict:
    """Regenerate carousel with feedback about weak scores."""
    scores = config.get("viral_score", {})
    weak = []
    if scores.get("curiosity", 0) < 7:
        weak.append("curiosity is too low — make the hook and open loops stronger")
    if scores.get("shareability", 0) < 7:
        weak.append("shareability is too low — add a stronger share trigger or pattern interrupt")
    if scores.get("emotion", 0) < 6:
        weak.append("emotion is too low — use more personal observations, not generic advice")
    if scores.get("observation_score", 0) < 6:
        weak.append("observation score is too low — replace theory with real experience language")

    feedback = "; ".join(weak)

    print(f"  Retry: Regenerating with feedback: {feedback}")

    if template == "hybrid_cover":
        return _generate_hybrid_config(topic, slide_count, hook_analysis, research_brief)
    return _generate_illustrated_config(topic, slide_count, hook_analysis, research_brief)


# ─── Merged Single-Call Prompt (Phase 1+2 combined) ─────────────────────
# Replaces the old 2-call (hook analysis → carousel gen) + Phase 3 validation
# with a single LLM call. ~50% faster, 50% cheaper, same output schema.

MERGED_PROMPT_BASE = """You are a viral content strategist specializing in educational social media (Instagram/TikTok carousels).

╔══════════════════════════════════════════════════════════════╗
║  MINDSET: Don't "make a carousel." Make people unable       ║
║  to stop swiping. Every slide must create a REASON to        ║
║  see the next slide.                                         ║
╚══════════════════════════════════════════════════════════════╝

{research_context}

STEP 1 — VIRAL HOOK ANALYSIS (do this internally, only output the summary)
- Identify 3-5 common beliefs your audience holds about this topic
- Find contrarian angles that challenge those beliefs
- Generate 5-10 hooks of different types: curiosity, contrarian, identity, fear, prediction
- Score each hook on: curiosity (0-10), emotion (0-10), shareability (0-10)
- Select the single best hook (highest combined score)
- Use REAL research data above for contrarian angles and statistics. Do NOT fabricate.

STEP 2 — CAROUSEL GENERATION using the selected hook

GENERIC LANGUAGE BLACKLIST (NEVER use these phrases):
{blacklist}

INSTEAD, use observational language:
- "Di kelas saya, saya mulai melihat pola..."
- "Selama mengajar, saya perhatikan..."
- "Banyak orang tidak sadar..."
- "10 tahun mengajar, dan baru tahun ke-5 saya paham..."
- "Saya dulu percaya... sampai..."
Observation > Theory. Real experience > Generic advice.
The brain trusts "Saya melihat" more than "Penelitian membuktikan".

EMOTIONAL ARC (follow strictly based on slide count):
{emotional_arc}

Each emotional beat maps to a layout:
- hook: numbered_tip (opening statement)
- curiosity: numbered_tip (creates open loop)
- problem: checklist or numbered_tip (lists what's wrong)
- escalation: comparison (shows the gap / before-after)
- hidden_truth: quote (powerful standalone statement)
- pattern_interrupt: stat_highlight (shocking number/data)
- reframe: numbered_tip (new perspective)
- actionable: checklist (things they can DO)
- conclusion: quote (closing thought)
- discussion_cta: closing (comment-driving CTA)

SWIPE LOOP RULES (CRITICAL):
- NEVER complete an idea in one slide
- End each slide with an open loop that makes them NEED the next slide
- Use "tapi...", "ternyata...", "inilah yang terjadi..." to bridge slides
- The reader must feel INCOMPLETE until they reach the last slide

PATTERN INTERRUPT (MANDATORY):
Include at least ONE statement that contradicts what the audience assumes is true.
Example: Topic "anak pintar" → "Anak paling pintar di kelas sering bukan yang paling sukses."

SHARE TRIGGER (MANDATORY):
At least one slide must contain a sentence that makes readers want to send it to someone.
Example: "Tag orang tua yang selalu menyalahkan gadget."

CTA RULES (NOT follow/save/share — those are WEAK):
CTA must provoke OPINION and drive COMMENTS.
Examples: "Setuju atau tidak?", "Siapa yang pernah mengalami ini?", "Debat: siapa yang benar?"

CONTENT RULES:
- Don't teach what the audience already knows
- Each content slide must have DIFFERENT information (no repetition)
- NEVER fabricate statistics, studies, or research citations
- If REAL statistics are provided in research data, use them with proper attribution
- If no real data available, use observational language instead of fake numbers

OUTPUT RULES:
- Return ONLY valid JSON, no markdown, no explanation
- All text content in Indonesian (Bahasa Indonesia)
- Cover image prompt in ENGLISH (for Gemini)
{template_specific}
"""

TEMPLATE_HYBRID = """
TEMPLATE: "hybrid_cover" — ONLY slide 0 (cover) gets an AI image prompt.
Content slides (1-N) use HTML/CSS typography layouts (NO image prompt needed).

SCHEMA:
{{
  "topic": "string",
  "caption": "Instagram caption in Indonesian (100-200 words, include 3-5 relevant hashtags)",
  "visual_style": "short style name",
  "color_palette": ["accent_color", "secondary_color", "text_dark", "bg_light"],
  "viral_score": {{
    "curiosity": 0-10,
    "emotion": 0-10,
    "shareability": 0-10,
    "controversy": 0-10,
    "observation_score": 0-10
  }},
  "emotional_arc": ["list of emotional beats used"],
  "slides": [
    {{
      "n": 0,
      "type": "cover",
      "layout": "cover",
      "title": "HOOK TEXT (the selected viral hook)",
      "subtitle": "Supporting curiosity line (makes them swipe to slide 2)",
      "overlay_text": "FULL viral hook text — exact same as title",
      "overlay_subtitle": "curiosity subtitle — exact same as subtitle",
      "image_prompt": "DETAILED English illustration prompt — NO TEXT in image, just artwork/background"
    }},
    {{
      "n": 1,
      "type": "point|data|quote|comparison",
      "layout": "numbered_tip|quote|checklist|stat_highlight|comparison",
      "emotional_beat": "curiosity|problem|escalation|hidden_truth|reframe|actionable|conclusion|pattern_interrupt",
      "title": "Slide title (Indonesian)",
      "body": "Main text content (Indonesian, 1-3 sentences)",
      "open_loop": "bridge sentence that makes them want the next slide"
    }},
    {{
      "n": "PLACEHOLDER_LAST_SLIDE_NUM (use INTEGER slide_count-1 here, NOT a string)",
      "type": "cta",
      "layout": "closing",
      "emotional_beat": "discussion_cta",
      "title": "OPINION-DRIVING CTA question",
      "body": "Optional supporting text",
      "icon": "single emoji or symbol"
    }}
  ],
  "hook_analysis": {{
    "selected_hook": "the winning hook text",
    "hook_type": "curiosity|contrarian|identity|fear|prediction",
    "viral_angle": "one sentence describing why this angle is viral",
    "pattern_interrupt": "one contrarian statement",
    "key_statistics": ["real stat or fact from research", "another real stat"]
  }}
}}

LAYOUT TYPES (choose best per content slide):
1. "numbered_tip" — Big number + title + description. Fields: number (string), title, body
2. "quote" — Large centered quote. Fields: body (the quote text), source (optional)
3. "checklist" — Title + list of items. Fields: title, items: [{{title, desc}}]
4. "stat_highlight" — Huge number/percentage centered. Fields: subtitle, stat_value, title, body
5. "comparison" — Side-by-side. Fields: title, left_label, right_label, left_items: [{{text, bold?}}], right_items: [{{text, bold?}}]
6. "closing" — CTA + comment trigger. Fields: title (opinion question), body, icon

COLOR PALETTE:
- Exactly 4 colors: [accent, secondary, dark_text, light_bg]
- Accent: vibrant (numbers, dots, lines)
- Dark text: near-black (#1a1a2e, #0f172a)
- Light bg: off-white (#fafafa, #f8f9fa)
- Good contrast is NON-NEGOTIABLE

COVER IMAGE PROMPT (slide 0 only):
- Full English prompt for an ILLUSTRATION/ARTWORK ONLY
- Subject, environment, style, color palette, "vertical 4:5 composition"
- DO NOT include any text in the image — text overlaid separately
- Leave visual breathing room at top or bottom for text placement
"""

TEMPLATE_ILLUSTRATED = """
TEMPLATE: "ai_illustrated" — ALL slides get AI image prompts (for Gemini).

SCHEMA:
{{
  "topic": "string",
  "caption": "Instagram caption in Indonesian (100-200 words with hashtags)",
  "visual_style": "named style",
  "color_palette": ["3-5 hex colors"],
  "viral_score": {{"curiosity": 0-10, "emotion": 0-10, "shareability": 0-10, "controversy": 0-10}},
  "slides": [
    {{
      "n": 0,
      "type": "cover|point|data|quote|cta",
      "emotional_beat": "hook|curiosity|problem|...",
      "overlay_text": "SHORT text (2-6 words, Indonesian, ALL CAPS)",
      "supporting_text": "1-2 sentence caption (Indonesian)",
      "image_prompt": "DETAILED English Gemini prompt with INCLUDE THIS TEXT section"
    }}
  ],
  "hook_analysis": {{
    "selected_hook": "the winning hook text",
    "hook_type": "curiosity|contrarian|identity|fear|prediction",
    "viral_angle": "one sentence describing why this angle is viral",
    "pattern_interrupt": "one contrarian statement",
    "key_statistics": ["real stat from research"]
  }}
}}

All slides MUST share the same visual style and color palette.
"""


# ─── Main Entry Point (optimized: 1 LLM call) ───────────────────────────

def generate_carousel_config(topic: str, slide_count: int = 5, template: str = "hybrid_cover") -> dict:
    """Generate viral-optimized carousel config from topic.

    Optimized pipeline (Jul 2026):
      Phase 0: Web Research — DuckDuckGo search for real data (free, ~3-5s)
      Phase 1: Single merged LLM call — hook analysis + carousel generation in one prompt
      (Phase 3 validation dropped — self-reported scores are circular; quality is prompt-driven)

    Cost: $0.00 with 9router Gemini Flash (primary), ~$0.002 with DeepSeek fallback.
    Time: ~5-8s (was 20-90s with old 2-6 call pipeline).

    Args:
        topic: Carousel topic
        slide_count: Number of slides (3-10)
        template: "hybrid_cover" or "ai_illustrated"

    Returns: valid carousel config dict with viral_score + hook_analysis.
    Raises: Exception on API failure or invalid JSON.
    """
    # Phase 0: Web research (unchanged — free, improves quality)
    research_brief = _research_topic(topic)

    # Build merged prompt (Phase 1+2 in one call)
    arc = EMOTIONAL_ARCS.get(slide_count, EMOTIONAL_ARCS[5])

    research_context = ""
    if research_brief:
        research_context = (
            "WEB RESEARCH DATA (use these REAL facts and statistics to ground your analysis):\n"
            f"{research_brief}\n\n"
            "Do NOT fabricate statistics. If research data has real numbers, use them. "
            "If not, use observational language instead of fake stats."
        )

    template_specific = TEMPLATE_HYBRID if template == "hybrid_cover" else TEMPLATE_ILLUSTRATED

    system_prompt = MERGED_PROMPT_BASE.format(
        research_context=research_context,
        blacklist=json.dumps(GENERIC_LANGUAGE_BLACKLIST, ensure_ascii=False),
        emotional_arc=", ".join(arc),
        template_specific=template_specific,
    )

    user_prompt = (
        f'Topic: "{topic}"\n'
        f'Number of slides: {slide_count}\n\n'
        f'Analyze this topic, find the most viral angle, then generate the complete carousel config. '
        f'Follow the emotional arc strictly. Every slide must have an open loop (except the last). '
        f'Include a pattern interrupt, share trigger, and opinion-driving CTA.'
    )
    if research_brief:
        # Research already injected into system prompt, but reinforce here
        pass

    print(f"  Merged call: hook analysis + carousel generation ({slide_count} slides, arc: {arc})...")
    config = _call_llm(system_prompt, user_prompt, max_tokens=5000)

    # Ensure topic is set
    if not config.get("topic"):
        config["topic"] = topic

    # Ensure hook_analysis exists (merge from config if LLM included it)
    if "hook_analysis" not in config:
        config["hook_analysis"] = {}
    ha = config["hook_analysis"]
    ha["research_snippets_found"] = len(research_brief.split("\n")) if research_brief else 0

    hook_text = ha.get("selected_hook", "?")
    hook_type = ha.get("hook_type", "?")
    print(f"  Selected hook: [{hook_type}] {hook_text}")

    print(f"  ✓ Config generated. Viral scores: {config.get('viral_score', {})}")
    return config
