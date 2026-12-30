"""Profiles and briefings for the ask Khabri demo archive."""

from base64 import b64decode
from hashlib import sha256
from secrets import token_urlsafe
from os import getenv
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator
import psycopg

from accounts import (
    GUEST_READER, READING_LEVELS, SESSION_COOKIE, SESSION_SECONDS,
    begin_session, end_session, get_signed_in_profile, guest_profile, public_profile,
)
from check_claim import ClaimRequest, check_claim
from llm import ModelRun, ModelUnavailable, TurnLimit
from news_agent import ChatRequest, GuestState, chat_turn
from news_feed.feed import load_feed, mark_story_seen
from news_search import ChangesQuery, read_article, read_passage, what_changed
from reader_actions import (
    BriefingOptions, FollowAction, HabitReport, Level, Preferences, ReaderActions, Slug, Subjects, Topics, topic_list,
)
from whatsapp import IncomingMessage, receive_whatsapp, verified_message

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


class ArchiveRequest(BaseModel):
    personal: bool = False
    minutes: int | None = Field(default=None, ge=1, le=60)
    story_count: int | None = Field(default=None, ge=1, le=50)
    level: Level | None = None
    topics: Topics | None = None
    subjects: Subjects | None = None
    following: dict[str, AwareDatetime | None] | None = Field(default=None, max_length=50)
    previous_visit: AwareDatetime | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)
    signup: bool = False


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
def save_preferences(preferences: Preferences, request: Request):
    dsn = database_url()
    try:
        ReaderActions(dsn, signed_in(request, dsn)).update_preferences(preferences)
    except ValueError:
        raise HTTPException(422, "Choose topics from the briefing settings.") from None


@app.post("/api/follows", status_code=204)
def update_follow(change: FollowRequest, request: Request):
    dsn = database_url()
    reader = ReaderActions(dsn, signed_in(request, dsn))
    if change.action == "seen":
        if change.article_slug:
            mark_story_seen(dsn, reader.reader_id, change.story_slug, article_slug=change.article_slug)
        return
    try:
        reader.follow_story(FollowAction(action=change.action, story_slug=change.story_slug))
    except ValueError:
        raise HTTPException(404, "That story is unavailable.") from None


@app.post("/api/habits", status_code=204)
def update_habits(report: HabitReport, request: Request):
    dsn = database_url()
    ReaderActions(dsn, signed_in(request, dsn)).record_habits(report)


def guest_feed(dsn, settings: ArchiveRequest):
    if settings.minutes is not None and settings.story_count is not None:
        raise HTTPException(422, "Choose either a reading time or a story count.")
    tags = None if settings.topics is None else topic_list(dsn).tags_of(settings.topics, settings.subjects)
    return load_feed(
        dsn, GUEST_READER, mode="briefing", minutes=settings.minutes, story_count=settings.story_count,
        previous_visit=settings.previous_visit, preferred_tags=tags,
        preferred_topics=settings.topics, reading_level=READING_LEVELS.get(settings.level),
        followed_stories=settings.following, include_catalogue=True,
    )


@app.post("/api/archive")
def archive(settings: ArchiveRequest, request: Request):
    dsn = database_url()
    try:
        if not settings.personal:
            return guest_feed(dsn, settings)
        profile = signed_in(request, dsn)
        try:
            options = BriefingOptions(minutes=settings.minutes, story_count=settings.story_count,
                                      topics=settings.topics, level=settings.level)
        except ValueError:
            raise HTTPException(422, "Check the requested briefing settings.") from None
        return ReaderActions(dsn, profile).get_briefing(options, catalogue=True)
    except ValueError:
        raise HTTPException(503, "The archive is unavailable. Check the database settings and the ie_mock _v3 tables.")


@app.get("/api/archive")
def preview():
    """A quick connection check for the deployed demo."""
    result = guest_feed(database_url(), ArchiveRequest())
    return {"status": "connected", "archive_articles": result["candidate_count"], "briefing_cards": len(result["cards"])}


class CheckRequest(ClaimRequest):
    text: str = Field("", max_length=3200)
    # The app shrinks a picture before sending it. Vercel accepts at most 4.5 MB for the whole request.
    image: str | None = Field(default=None, max_length=4_000_000)
    guest: bool = False

    @field_validator("image")
    @classmethod
    def real_picture(cls, image):
        if image is None:
            return None
        kind, _, data = image.partition(";base64,")
        start = {"data:image/jpeg": b"\xff\xd8\xff", "data:image/png": b"\x89PNG", "data:image/webp": b"RIFF"}.get(kind)
        # b64decode raises a ValueError for anything that is not base64.
        if not start or not b64decode(data, validate=True).startswith(start):
            raise ValueError("Not a supported picture.")
        return image

    @model_validator(mode="after")
    def something_to_check(self):
        if not self.text.strip() and not self.image:
            raise ValueError("Send text, a link or a picture.")
        return self


def request_reader(request, local):
    dsn = database_url()
    if local is None:
        return ReaderActions(dsn, signed_in(request, dsn))
    return ReaderActions(dsn, guest_profile(dsn), local_settings=local.preferences, local_follows=local.following)


def conversation_key(request, response, reader):
    if not reader.guest:
        return request.cookies[SESSION_COOKIE]
    key = request.cookies.get("khabri_guest_chat") or token_urlsafe(32)
    response.set_cookie("khabri_guest_chat", key, httponly=True, samesite="lax", max_age=1800,
                        secure=request.url.scheme == "https" or bool(getenv("VERCEL")))
    return key


@app.exception_handler(ModelUnavailable)
@app.exception_handler(TurnLimit)
async def model_error(request: Request, error: Exception):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.post("/api/chat")
def chat(turn: ChatRequest, request: Request, response: Response):
    reader = request_reader(request, turn.guest)
    key = conversation_key(request, response, reader)
    run = ModelRun(scope=sha256(key.encode()).hexdigest())
    try:
        result = chat_turn(reader, turn, key, run)
    finally:
        trace = run.finish()
    return {**result, "trace": trace}


@app.post("/api/whatsapp")
def whatsapp(message: Annotated[IncomingMessage, Depends(verified_message)], tasks: BackgroundTasks):
    return receive_whatsapp(database_url(), message, tasks)


@app.post("/api/check-claim")
def check(claim: CheckRequest, request: Request, response: Response):
    reader = request_reader(request, GuestState() if claim.guest else None)
    key = conversation_key(request, response, reader)
    run = ModelRun(scope=sha256(key.encode()).hexdigest())
    try:
        with run.tool("check_claim"):
            result = check_claim(reader, claim, run, claim.image)
    finally:
        trace = run.finish()
    return {**result, "trace": trace}


class ChangesRequest(ChangesQuery):
    guest: GuestState | None = None


@app.post("/api/changes")
def changes(query: ChangesRequest, request: Request):
    return what_changed(request_reader(request, query.guest), query)


@app.get("/api/article")
def article(slug: Slug, level: Level = "Standard"):
    result = read_article(database_url(), slug, level)
    if not result:
        raise HTTPException(404, "That report is unavailable in the demo archive.")
    return result


@app.get("/api/passage")
def passage(article_slug: Slug, position: Annotated[int, Query(ge=1, le=10000)]):
    result = read_passage(database_url(), article_slug, position)
    if not result:
        raise HTTPException(404, "That passage is unavailable in the demo archive.")
    return result
