"""Profiles and briefings for the ask Khabri mock archive."""

from datetime import time
from os import getenv
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field
import psycopg

from accounts import (
    GUEST_READER, READING_LEVELS, SESSION_COOKIE, SESSION_SECONDS,
    begin_session, end_session, get_signed_in_profile, guest_profile, public_profile,
)
from news_feed.feed import follow_story, load_feed

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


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
    personal: bool = False
    minutes: int | None = Field(default=None, ge=1, le=60)
    story_count: int | None = Field(default=None, ge=1, le=50)
    level: Literal["Plain", "Standard", "Professional", "Technical"] | None = None
    topics: list[str] | None = Field(default=None, max_length=16)
    following: dict[str, AwareDatetime | None] | None = Field(default=None, max_length=50)
    previous_visit: AwareDatetime | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)
    signup: bool = False


class PreferencesRequest(BaseModel):
    topics: list[str] = Field(max_length=16)
    level: Literal["Plain", "Standard", "Professional"]
    time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    minutes: int = Field(ge=1, le=60)
    story_count: int | None = Field(default=None, ge=1, le=50)


class FollowRequest(BaseModel):
    action: Literal["follow", "unfollow", "seen"]
    story_slug: str = Field(min_length=1, max_length=128)
    article_slug: str | None = Field(default=None, min_length=1, max_length=128)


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


@app.exception_handler(psycopg.Error)
async def database_error(request: Request, error: psycopg.Error):
    return JSONResponse({"detail": "The database is unavailable. Check the database settings and install-reader-accounts.sql."},
                        status_code=503)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    # Keep submitted credentials out of validation responses.
    return JSONResponse({"detail": "Check the information you entered and try again."}, status_code=422)


def signed_in(request: Request, dsn):
    token = request.cookies.get(SESSION_COOKIE)
    profile = get_signed_in_profile(dsn, token) if token else None
    if not profile:
        raise HTTPException(401, "Please sign in again.")
    expected = request.headers.get("X-Khabri-Profile")
    if expected and expected != profile["reader_id"]:
        raise HTTPException(409, "The signed-in account changed. Reload this tab to continue.")
    return profile


@app.get("/api/session")
def session(request: Request, guest: bool = False):
    if guest:
        return public_profile(guest_profile(database_url()))
    if SESSION_COOKIE not in request.cookies:
        return None
    return public_profile(signed_in(request, database_url()))


@app.post("/api/session")
def sign_in(credentials: LoginRequest, request: Request, response: Response):
    token, profile = begin_session(
        database_url(), credentials.username, credentials.password,
        signup=credentials.signup, previous_token=request.cookies.get(SESSION_COOKIE),
    )
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.url.scheme == "https" or bool(getenv("VERCEL")), samesite="lax")
    return public_profile(profile)


@app.delete("/api/session", status_code=204)
def sign_out(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        end_session(database_url(), token)
    response.delete_cookie(SESSION_COOKIE, httponly=True,
                           secure=request.url.scheme == "https" or bool(getenv("VERCEL")), samesite="lax")


@app.put("/api/profile", status_code=204)
def save_preferences(preferences: PreferencesRequest, request: Request):
    dsn = database_url()
    profile = signed_in(request, dsn)
    topics = list(dict.fromkeys(preferences.topics))
    if any(topic not in _TOPIC_TAGS for topic in topics):
        raise HTTPException(422, "Choose topics from the briefing settings.")
    tags = sorted({tag for topic in topics for tag in _TOPIC_TAGS[topic]})
    with psycopg.connect(dsn, connect_timeout=10) as connection:
        connection.execute(
            """
            UPDATE ie_mock.readers
            SET topics = %s, reading_level = %s, briefing_minutes = %s,
                briefing_story_count = %s, briefing_local_time = %s
            WHERE reader_id = %s
            """,
            (topics, READING_LEVELS[preferences.level], preferences.minutes,
             preferences.story_count, time.fromisoformat(preferences.time), profile["reader_id"]),
        )
        connection.execute("DELETE FROM ie_mock.reader_tags WHERE reader_id = %s", (profile["reader_id"],))
        connection.execute(
            "INSERT INTO ie_mock.reader_tags (reader_id, tag) SELECT %s, tag FROM ie_mock.tags WHERE tag = ANY(%s)",
            (profile["reader_id"], tags),
        )


@app.post("/api/follows", status_code=204)
def update_follow(change: FollowRequest, request: Request):
    dsn = database_url()
    reader = signed_in(request, dsn)["reader_id"]
    if change.action == "follow":
        try:
            follow_story(dsn, reader, change.story_slug)
        except ValueError:
            raise HTTPException(404, "That story is unavailable.") from None
        return
    with psycopg.connect(dsn, connect_timeout=10) as connection:
        if change.action == "unfollow":
            connection.execute("DELETE FROM ie_mock.story_follows WHERE reader_id = %s AND story_slug = %s",
                               (reader, change.story_slug))
        else:
            connection.execute(
                """
                UPDATE ie_mock.story_follows f
                SET last_seen_at = greatest(f.last_seen_at, a.published_at)
                FROM ie_mock.articles a
                WHERE f.reader_id = %s AND f.story_slug = %s AND a.story_slug = f.story_slug
                  AND a.slug = %s AND a.published_at <= now() AND a.role IN ('update', 'correction')
                """,
                (reader, change.story_slug, change.article_slug),
            )


def guest_feed(dsn, settings: ArchiveRequest):
    if settings.minutes is not None and settings.story_count is not None:
        raise HTTPException(422, "Choose either a reading time or a story count.")
    tags = None if settings.topics is None else frozenset(
        tag for topic in settings.topics for tag in _TOPIC_TAGS.get(topic, ())
    )
    return load_feed(
        dsn, GUEST_READER, mode="briefing", minutes=settings.minutes, story_count=settings.story_count,
        previous_visit=settings.previous_visit, preferred_tags=tags, reading_level=READING_LEVELS.get(settings.level),
        followed_stories=settings.following, include_catalogue=True,
    )


@app.post("/api/archive")
def archive(settings: ArchiveRequest, request: Request):
    dsn = database_url()
    try:
        if not settings.personal:
            return guest_feed(dsn, settings)
        profile = signed_in(request, dsn)
        count = profile["briefing_story_count"]
        return load_feed(
            dsn, profile["reader_id"], mode="briefing", story_count=count, include_catalogue=True,
        )
    except ValueError:
        raise HTTPException(503, "The mock archive is unavailable. Check the database settings and ie_mock tables.")


@app.get("/api/archive")
def preview():
    """A quick connection check for the deployed demo."""
    result = guest_feed(database_url(), ArchiveRequest())
    return {"status": "connected", "archive_articles": result["candidate_count"], "briefing_cards": len(result["cards"])}
