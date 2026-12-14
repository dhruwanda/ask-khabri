"""Reader operations shared by the settings screen and the chat tools."""

from datetime import datetime, time, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, model_validator

from accounts import GUEST_READER, READING_LEVELS, public_profile
from news_feed import feed

TOPIC_TAGS = {
    "India": ("policy", "elections", "public-spending", "local-government"),
    "Delhi": ("air-quality", "traffic", "weather"),
    "Economy": ("banking", "household-finance", "monetary-policy", "finance", "loans"),
    "Civic": ("local-government", "public-spending", "air-quality", "local-services"),
    "Sport": ("sports", "chess"), "Science": ("research", "metabolism", "weather"),
    "World": ("diplomacy",), "Politics": ("policy", "elections"),
    "Technology": ("scam-awareness", "data-visualisation"),
    "Health": ("public-health", "metabolism"), "Climate": ("air-quality", "weather", "heat", "water"),
    "Education": ("research",), "Culture": ("culture",), "Business": ("banking", "finance", "aviation"),
    "Law": ("policy", "consumer-rights"), "Transport": ("travel", "rail", "aviation", "traffic"),
}
Level = Literal["Plain", "Standard", "Professional"]
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
StoryCount = Annotated[int, Field(strict=True, ge=1, le=50)]
LocalTime = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)]
Topics = Annotated[list[str], Field(max_length=16)]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileQuery(Arguments):
    section: Literal["overview", "preferences", "following", "reading_progress"] = "overview"


class BriefingOptions(Arguments):
    minutes: Minutes | None = None
    story_count: StoryCount | None = None
    topics: Topics | None = None
    level: Level | None = None

    @model_validator(mode="after")
    def validate_options(self):
        if self.minutes is not None and self.story_count is not None:
            raise ValueError("Choose either a reading time or a story count.")
        tags_for(self.topics or [])
        return self


class Preferences(Arguments):
    topics: Topics
    level: Level
    time: LocalTime
    minutes: Minutes
    story_count: StoryCount | None = None

    @model_validator(mode="after")
    def validate_topics(self):
        tags_for(self.topics)
        self.topics = list(dict.fromkeys(self.topics))
        return self


class PreferenceChanges(Arguments):
    add_topics: Topics = Field(default_factory=list)
    remove_topics: Topics = Field(default_factory=list)
    minutes: Minutes | None = None
    story_count: StoryCount | None = None
    level: Level | None = None
    time: LocalTime | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        tags_for(self.add_topics + self.remove_topics)
        if set(self.add_topics).intersection(self.remove_topics):
            raise ValueError("A topic cannot be added and removed together.")
        if self.minutes is not None and self.story_count is not None:
            raise ValueError("Choose one default briefing limit.")
        if not (self.add_topics or self.remove_topics or self.model_dump(exclude_none=True, exclude={"add_topics", "remove_topics"})):
            raise ValueError("Choose a setting to change.")
        return self


class FollowAction(Arguments):
    story_slug: Slug
    action: Literal["follow", "unfollow"] = "follow"


def tags_for(topics):
    unknown = [topic for topic in topics if topic not in TOPIC_TAGS]
    if unknown:
        raise ValueError("Choose topics from the briefing settings.")
    return frozenset(tag for topic in topics for tag in TOPIC_TAGS[topic])


def settings_from(profile):
    return Preferences(topics=profile["topics"] or [], level={
        "plain": "Plain", "normal": "Standard", "complex": "Professional",
    }[profile["reading_level"]], minutes=profile["briefing_minutes"],
        story_count=profile["briefing_story_count"], time=profile["briefing_local_time"].strftime("%H:%M"))


def merge_settings(current, change):
    if isinstance(change, Preferences):
        return change
    topics = [topic for topic in current.topics if topic not in change.remove_topics]
    topics = list(dict.fromkeys([*topics, *change.add_topics]))
    edited = change.model_dump(exclude_none=True, exclude={"add_topics", "remove_topics"})
    if change.minutes is not None:
        edited["story_count"] = None
    return Preferences(**(current.model_dump() | edited | {"topics": topics}))


def profile_fields(settings):
    return dict(topics=settings.topics, reading_level=READING_LEVELS[settings.level],
                briefing_local_time=time.fromisoformat(settings.time), briefing_minutes=settings.minutes,
                briefing_story_count=settings.story_count)


class ReaderActions:
    """The route supplies the reader. Guest changes are returned to the browser."""

    def __init__(self, dsn, profile, *, local_settings=None, local_follows=None):
        self.dsn = dsn
        self.profile = dict(profile)
        self.reader_id = profile["reader_id"]
        self.guest = self.reader_id == GUEST_READER
        self.local_follows = local_follows if self.guest else None
        self.local_settings = local_settings if self.guest else None
        if self.local_settings:
            self.profile.update(profile_fields(self.local_settings))

    def get_reader_profile(self, query):
        """Describe the active reader using the same settings and follows as the app."""
        section = query.section
        profile = {"guest": self.guest}
        lines = []
        if section == "overview":
            if self.guest:
                lines.append("You're using the guest profile in this browser.")
            else:
                profile["username"] = self.reader_id
                lines.append(f"You're signed in as {self.reader_id}.")

        if section in ("overview", "preferences"):
            settings = settings_from(self.profile)
            saved = self.local_settings is not None if self.guest else self.profile["topics"] is not None
            count = settings.story_count
            if count is None:
                limit = f"{settings.minutes} minute" if settings.minutes == 1 else f"{settings.minutes} minutes"
            else:
                limit = "1 story" if count == 1 else f"{count} stories"
            profile["preferences"] = settings.model_dump(exclude={"minutes"} if count is not None else {"story_count"})
            profile["preferences_saved"] = saved
            if not saved:
                lines.append("You're using the default briefing settings.")
            lines.append(f"Your briefing is set to {limit} in {settings.level} language. "
                         f"Your preferred briefing time is {settings.time}.")
            if settings.topics:
                lines.append("Your briefing topics include " + ", ".join(settings.topics) + ".")
            else:
                lines.append("You have no briefing topics selected.")

        if section in ("overview", "following", "reading_progress"):
            checkpoints = self.follows()
            stories = []
            if checkpoints:
                with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10) as conn:
                    stories = conn.execute("SELECT slug, title FROM ie_mock.stories WHERE slug=ANY(%s) "
                                           "ORDER BY title, slug", (list(checkpoints),)).fetchall()
            for story in stories:
                story["last_seen_at"] = checkpoints[story["slug"]]
            profile["followed_stories"] = stories
            if section == "reading_progress" and stories:
                for story in stories:
                    seen = story["last_seen_at"]
                    if seen:
                        when = seen.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M IST")
                        lines.append(f"Your reading checkpoint for “{story['title']}” is {when}.")
                    else:
                        lines.append(f"You have no reading checkpoint yet for “{story['title']}”.")
            elif stories:
                lines.append("You're following " + ", ".join(f"“{s['title']}”" for s in stories) + ".")
            else:
                lines.append("You aren't following any stories yet.")

        # The frontend treats top-level preferences and following as writes to browser state.
        return {"profile": profile, "text": " ".join(lines)}

    def get_briefing(self, options, *, catalogue=False):
        count = options.story_count if options.minutes is None else None
        if options.minutes is None and count is None:
            count = self.profile["briefing_story_count"]
        topics = options.topics
        level = options.level
        minutes = options.minutes
        if self.local_settings:
            topics = self.local_settings.topics if topics is None else topics
            level = level or self.local_settings.level
            if count is None and minutes is None:
                minutes = self.local_settings.minutes
        return feed.load_feed(
            self.dsn, self.reader_id, mode="briefing", minutes=minutes, story_count=count,
            preferred_tags=None if topics is None else tags_for(topics), reading_level=READING_LEVELS.get(level),
            followed_stories=self.local_follows, include_catalogue=catalogue,
        )

    def update_preferences(self, change):
        if self.guest:
            self.local_settings = merge_settings(settings_from(self.profile), change)
            self.profile.update(profile_fields(self.local_settings))
        else:
            with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10) as conn:
                # Re-read under the lock so simultaneous edits to different settings both survive.
                row = conn.execute("SELECT * FROM ie_mock.readers WHERE reader_id = %s FOR UPDATE",
                                   (self.reader_id,)).fetchone()
                if row is None:
                    raise ValueError("Reader profile unavailable.")
                saved = merge_settings(settings_from(row), change)
                values = profile_fields(saved) | {"reader_id": self.reader_id}
                conn.execute("""
                    UPDATE ie_mock.readers SET topics=%(topics)s, reading_level=%(reading_level)s,
                    briefing_minutes=%(briefing_minutes)s, briefing_story_count=%(briefing_story_count)s,
                    briefing_local_time=%(briefing_local_time)s WHERE reader_id=%(reader_id)s
                """, values)
                if isinstance(change, Preferences) or change.add_topics or change.remove_topics:
                    conn.execute("DELETE FROM ie_mock.reader_tags WHERE reader_id=%s", (self.reader_id,))
                    conn.execute("""INSERT INTO ie_mock.reader_tags (reader_id, tag)
                        SELECT %s, tag FROM ie_mock.tags WHERE tag=ANY(%s)""",
                        (self.reader_id, sorted(tags_for(saved.topics))))
            self.profile.update(values)
        return public_profile(self.profile)["preferences"]

    def follows(self):
        if self.local_follows is not None:
            return self.local_follows.copy()
        with psycopg.connect(self.dsn, connect_timeout=10) as conn:
            return dict(conn.execute("SELECT story_slug, last_seen_at FROM ie_mock.story_follows WHERE reader_id=%s",
                                     (self.reader_id,)).fetchall())

    def follow_story(self, change):
        if self.guest:
            follows = self.follows()
            already = change.story_slug in follows
            if change.action == "follow":
                follows.setdefault(change.story_slug, datetime.now(timezone.utc))
                status = "already_following" if already else "following"
            else:
                follows.pop(change.story_slug, None)
                status = "unfollowed"
            self.local_follows = follows
            return {"status": status, "following": follows}
        if change.action == "follow":
            return {"status": feed.follow_story(self.dsn, self.reader_id, change.story_slug)["status"]}
        with psycopg.connect(self.dsn, connect_timeout=10) as conn:
            conn.execute("DELETE FROM ie_mock.story_follows WHERE reader_id=%s AND story_slug=%s",
                         (self.reader_id, change.story_slug))
        return {"status": "unfollowed"}
