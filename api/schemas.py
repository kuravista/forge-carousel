"""Carousel Forge — Pydantic schemas."""
from pydantic import BaseModel, Field, field_validator
from typing import Optional, Any
from datetime import datetime

# Patterns that indicate JS serialization artifacts (client-side bugs)
_GARBAGE_VALUES = {"[object object]", "undefined", "nan", "null"}


def _clean_text(v):
    """Sanitize text fields: reject non-strings and known garbage patterns."""
    if v is None:
        return None
    if not isinstance(v, str):
        return None  # catches JS [object Object] from dict/list values
    cleaned = v.strip()
    if cleaned.lower() in _GARBAGE_VALUES:
        return None
    return cleaned if cleaned else None


class ContentContextSlide(BaseModel):
    """A single slide in content_context (user-provided draft)."""
    purpose: Optional[str] = None
    text: Optional[str] = None
    main_text: Optional[str] = None  # alias for text
    visual_prompt: Optional[str] = None
    image_prompt: Optional[str] = None  # alias
    emotional_tone: Optional[str] = None
    tone: Optional[str] = None  # alias

    model_config = {"extra": "allow"}

    @field_validator("text", "main_text", "purpose", mode="before")
    @classmethod
    def sanitize_text_fields(cls, v):
        return _clean_text(v)


class ContentContext(BaseModel):
    """Draft content submitted for scoring + optional refinement."""
    hook: Optional[str] = None
    hook_text: Optional[str] = None  # alias
    angle: Optional[str] = None
    cta: Optional[str] = None
    cta_text: Optional[str] = None  # alias
    slides: list[ContentContextSlide] = Field(default_factory=list)

    model_config = {"extra": "allow"}

    @field_validator("hook", "hook_text", "angle", "cta", "cta_text", mode="before")
    @classmethod
    def sanitize_top_fields(cls, v):
        return _clean_text(v)


class CreateJobRequest(BaseModel):
    topic: str = Field(..., description="Topic for the carousel")
    provider: str = Field("gemini", description="Image gen provider: gemini or chatgpt")
    slide_count: int = Field(5, ge=3, le=10, description="Number of slides (3-10)")
    template: str = Field("ai_illustrated", description="Template: 'ai_illustrated' (all Gemini) or 'hybrid_cover' (cover Gemini + content HTML/CSS)")
    webhook_url: Optional[str] = None
    include_promo: bool = True  # append random promo slide at end
    content_context: Optional[ContentContext] = None  # if provided, score + refine instead of generating from scratch


class SlideInfo(BaseModel):
    # Allow arbitrary extra fields (layout, title, body, number, stat_value, etc.)
    # This is needed because hybrid_cover slides have different fields per layout type
    model_config = {"extra": "allow"}
    
    n: int
    type: str = ""
    status: str = "pending"
    r2_key: Optional[str] = None
    image_url: Optional[str] = None
    error: Optional[str] = None

    @field_validator("n", mode="before")
    @classmethod
    def coerce_n_to_int(cls, v):
        """Coerce non-int slide numbers (e.g. 'last', 'final') to 0.
        LLM sometimes generates string labels instead of integers."""
        if isinstance(v, int):
            return v
        try:
            return int(v)
        except (ValueError, TypeError):
            return 0


class JobResponse(BaseModel):
    job_id: int
    status: str
    topic: str
    provider: str
    caption: Optional[str] = None
    visual_style: Optional[str] = None
    color_palette: list = []
    slide_count: int
    slides_done: int
    slides: list[SlideInfo] = []
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class JobListResponse(BaseModel):
    jobs: list[JobResponse]
    total: int


class HealthResponse(BaseModel):
    status: str
    queue_depth: int
    browser_ok: bool = False
    # ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
    # friday_remote_ok: bool
    # friday_extensions: int
    # ── end friday remote ──
