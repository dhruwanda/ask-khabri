"""Read-only news feed for the ask Khabri mock archive."""

from os import getenv
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, Field
import psycopg

from news_feed.feed import load_feed

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

_TOPIC_TAGS = {
    "India": ("policy", "elections", "public-spending", "local-government"),
    "Delhi": ("air-quality", "traffic", "weather"),
    "Economy": ("banking", "household-finance", "monetary-policy", "finance", "loans"),
    "Civic": ("local-government", "public-spending", "air-quality", "local-services"),
    "Sport": ("sports", "chess"),
    "Science": ("research", "metabolism", "weather"),
    "World": ("diplomacy",),
    "Politics": ("policy", "elections"),
    "Technology": ("scam-awareness", "data-visualisation"),
    "Health": ("public-health", "metabolism"),
    "Climate": ("air-quality", "weather", "heat", "water"),
    "Education": ("research",),
    "Culture": ("culture",),
    "Business": ("banking", "finance", "aviation"),
    "Law": ("policy", "consumer-rights"),
    "Transport": ("travel", "rail", "aviation", "traffic"),
}


class ArchiveRequest(BaseModel):
    minutes: int | None = Field(default=None, ge=1, le=60)
    story_count: int | None = Field(default=None, ge=1, le=50)
    level: Literal["Plain", "Standard", "Professional", "Technical"] = "Standard"
    topics: list[str] | None = Field(default=None, max_length=16)
    following: dict[str, AwareDatetime | None] | None = Field(default=None, max_length=50)
    previous_visit: AwareDatetime | None = None


def database_url():
    configured = getenv("DATABASE_URL")
    if configured:
        return configured
    pooler = getenv("SUPABASE_POOLER_URI", "").strip()
    password = getenv("SUPABASE_DB_PASSWORD")
    if not pooler.startswith(("postgresql://", "postgres://")) or not password:
        raise HTTPException(503, "Add the Supabase URI and database password in Vercel.")
    token = next((t for t in ("[YOUR-DATABASE-PASSWORD]", "[YOUR-PASSWORD]") if t in pooler), None)
    if token is None:
        raise HTTPException(503, "Use the Supabase pooler URI with its password placeholder.")
    dsn = pooler.replace(token, quote(password, safe=""), 1)
    if "sslmode=" not in dsn:
        dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
    return dsn


@app.post("/api/archive")
def archive(request: ArchiveRequest, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    if request.minutes is not None and request.story_count is not None:
        raise HTTPException(422, "Choose either a reading time or a story count.")
    tags = None if request.topics is None else frozenset(
        tag for topic in request.topics for tag in _TOPIC_TAGS.get(topic, ())
    )
    try:
        return load_feed(
            database_url(),
            "demo-web",
            mode="briefing",
            minutes=request.minutes,
            story_count=request.story_count,
            previous_visit=request.previous_visit,
            preferred_tags=tags,
            reading_level={
                "Plain": "plain", "Standard": "normal", "Professional": "complex", "Technical": "complex",
            }[request.level],
            followed_stories=request.following,
            include_catalogue=True,
        )
    except (psycopg.Error, ValueError):
        raise HTTPException(503, "The mock archive is unavailable. Check the database settings and ie_mock tables.")


@app.get("/api/archive")
def preview(response: Response):
    """A quick connection check for the deployed demo."""
    result = archive(ArchiveRequest(), response)
    return {"status": "connected", "archive_articles": result["candidate_count"], "briefing_cards": len(result["cards"])}
