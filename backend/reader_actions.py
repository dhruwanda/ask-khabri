"""Reader operations shared by the settings screen and the chat tools."""

from datetime import datetime, time, timezone
import re
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from cachetools import TTLCache, cached
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from accounts import GUEST_READER, LEVEL_NAMES, READING_LEVELS, public_profile
from news_feed import feed

# A guest's browser may still hold the names used before the reading levels were renamed.
Level = Annotated[Literal["Simple", "Standard", "Professional"],
                  BeforeValidator(lambda v: {"Plain": "Simple", "Technical": "Professional"}.get(v, v) if isinstance(v, str) else v)]
Minutes = Annotated[int, Field(strict=True, ge=1, le=60)]
StoryCount = Annotated[int, Field(strict=True, ge=1, le=50)]
LocalTime = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)]
TopicName = Annotated[str, Field(min_length=1, max_length=80)]
Topics = Annotated[list[TopicName], Field(max_length=16)]
Subjects = Annotated[list[TopicName], Field(max_length=40)]


class TopicList:
    """The broad topics, and the narrower subjects, people, organisations and places inside or beside them."""

    def __init__(self, topics, tags):
        self.topics = topics                                  # topic name -> its tags
        self.tags = {row["tag"]: row for row in tags}
        self.tag_for = {row["name"]: row["tag"] for row in tags}
        self.subjects = [row["name"] for row in tags if row["kind"] == "subject"]
        self._names, self._other = {}, {}
        for row in tags:
            for word in (row["tag"], row["name"]):
                self._names[self.key(word)] = row["name"]
            for word in row["other_names"]:
                self._other.setdefault(self.key(word), []).append(row["name"])
        self._topics = {self.key(name): name for name in topics}

    @staticmethod
    def key(text):
        """Ignore case, punctuation, simple plurals and words such as "news"."""
        words = re.findall(r"\w+", text.casefold().replace("_", " "))
        kept = [w for w in words if w not in ("news", "stories", "updates", "coverage", "the")] or words
        return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in kept)

    def match(self, words):
        """Sort a reader's words into topics, subjects, unclear words and words that match nothing."""
        found = {"topics": [], "subjects": [], "unclear": {}, "unmatched": []}
        for word in dict.fromkeys(words):
            key = self.key(word)
            others = self._other.get(key, [])
            if key in self._topics:
                found["topics"].append(self._topics[key])
            elif key in self._names:
                found["subjects"].append(self._names[key])
            elif len(others) == 1:
                found["subjects"].append(others[0])
            elif others:
                found["unclear"][word] = others
            else:
                found["unmatched"].append(word)
        return found

    def exact(self, word):
        """The tags of a topic or subject called exactly this, not merely related to it."""
        key = self.key(word)
        if key in self._topics:
            return self._topics[key], self.topics[self._topics[key]]
        if key in self._names:
            return self._names[key], [self.tag_for[self._names[key]]]
        return None, []

    def tags_of(self, topics, subjects=()):
        """Skip names that are no longer in the list, such as ones saved in an old browser."""
        return frozenset([tag for name in topics or () for tag in self.topics.get(name, ())]
                         + [self.tag_for[name] for name in subjects or () if name in self.tag_for])


@cached(TTLCache(maxsize=4, ttl=300))
def topic_list(dsn):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        topics = conn.execute("""SELECT name, ARRAY(SELECT tag FROM ie_mock.topic_tags_v3 WHERE topic=name ORDER BY tag) AS tags
            FROM ie_mock.topics_v3 ORDER BY position""").fetchall()
        tags = conn.execute("SELECT tag, name, kind, other_names FROM ie_mock.tags_v3 ORDER BY name").fetchall()
    return TopicList({row["name"]: row["tags"] for row in topics}, tags)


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
        return self


class Preferences(Arguments):
    topics: Topics
    subjects: Subjects | None = Field(None, description="Narrower choices. None keeps the saved ones.")
    level: Level
    time: LocalTime
    minutes: Minutes
    story_count: StoryCount | None = None

    @model_validator(mode="after")
    def validate_topics(self):
        self.topics = list(dict.fromkeys(self.topics))
        if self.subjects is not None:
            self.subjects = list(dict.fromkeys(self.subjects))
        return self


class PreferenceChanges(Arguments):
    add_topics: Topics = Field(default_factory=list, description="Topic or subject names from the lists, closest in meaning to the reader's words. For a person, organisation or place, its name.")
    remove_topics: Topics = Field(default_factory=list)
    minutes: Minutes | None = None
    story_count: StoryCount | None = None
    level: Level | None = None
    time: LocalTime | None = None

    @model_validator(mode="after")
    def validate_changes(self):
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


def settings_from(profile):
    return Preferences(topics=profile["topics"] or [], subjects=profile["subjects"],
        level=LEVEL_NAMES[profile["reading_level"]], minutes=profile["briefing_minutes"],
        story_count=profile["briefing_story_count"], time=profile["briefing_local_time"].strftime("%H:%M"))


def merge_settings(current, change, added=None, removed=None):
    if isinstance(change, Preferences):
        return change if change.subjects is not None else change.model_copy(update={"subjects": current.subjects})
    edited = change.model_dump(exclude_none=True, exclude={"add_topics", "remove_topics"})
    if change.minutes is not None:
        edited["story_count"] = None
    for kind in ("topics", "subjects"):
        kept = [name for name in getattr(current, kind) if name not in (removed or {}).get(kind, ())]
        edited[kind] = list(dict.fromkeys([*kept, *(added or {}).get(kind, ())]))
    edited["subjects"].sort()
    return Preferences(**(current.model_dump() | edited))


def profile_fields(settings):
    return dict(topics=settings.topics, subjects=settings.subjects or [], reading_level=READING_LEVELS[settings.level],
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

    @property
    def topics(self):
        return topic_list(self.dsn)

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
            if settings.topics or settings.subjects:
                lines.append("Your briefing topics include " + ", ".join(settings.topics + settings.subjects) + ".")
            else:
                lines.append("You have no briefing topics selected.")

        if section in ("overview", "following", "reading_progress"):
            checkpoints = self.follows()
            stories = []
            if checkpoints:
                with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10) as conn:
                    stories = conn.execute("SELECT slug, title FROM ie_mock.stories_v3 WHERE slug=ANY(%s) "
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
        level = options.level
        minutes = options.minutes
        tags = topics = None
        if options.topics is not None:
            asked = self.topics.match(options.topics)
            topics = asked["topics"]
            tags = self.topics.tags_of(topics, asked["subjects"])
        if self.local_settings:
            if tags is None:
                topics = self.local_settings.topics
                tags = self.topics.tags_of(topics, self.local_settings.subjects)
            level = level or self.local_settings.level
            if count is None and minutes is None:
                minutes = self.local_settings.minutes
        return feed.load_feed(
            self.dsn, self.reader_id, mode="briefing", minutes=minutes, story_count=count,
            preferred_tags=tags, preferred_topics=topics, reading_level=READING_LEVELS.get(level),
            followed_stories=self.local_follows, include_catalogue=catalogue,
        )

    def update_preferences(self, change):
        """Save settings. Words that match no single topic or subject are reported, never guessed."""
        added = removed = None
        if isinstance(change, Preferences):
            unknown = [n for n in change.topics if n not in self.topics.topics]
            unknown += [n for n in change.subjects or [] if n not in self.topics.tag_for]
            if unknown:
                raise ValueError("Choose topics from the briefing settings.")
        else:
            added, removed = self.topics.match(change.add_topics), self.topics.match(change.remove_topics)
            self.request_topics(added["unmatched"])
        report = {
            "added": added["topics"] + added["subjects"] if added else [],
            "unclear": added["unclear"] | removed["unclear"] if added else {},
            "unmatched": added["unmatched"] if added else [],
            "not_followed": removed["unmatched"] if removed else [],
        }
        if added is not None:
            matched = added["topics"] + added["subjects"] + removed["topics"] + removed["subjects"]
            if not matched and not change.model_dump(exclude_none=True, exclude={"add_topics", "remove_topics"}):
                return report | {"preferences": None}

        if self.guest:
            self.local_settings = saved = merge_settings(settings_from(self.profile), change, added, removed)
            self.profile.update(profile_fields(saved))
        else:
            with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10) as conn:
                # Re-read under the lock so simultaneous edits to different settings both survive.
                row = conn.execute("SELECT * FROM ie_mock.readers_v3 WHERE reader_id = %s FOR UPDATE",
                                   (self.reader_id,)).fetchone()
                if row is None:
                    raise ValueError("Reader profile unavailable.")
                picked = conn.execute("""SELECT t.name FROM ie_mock.reader_tags_v3 p JOIN ie_mock.tags_v3 t USING (tag)
                    WHERE p.reader_id=%s ORDER BY t.name""", (self.reader_id,)).fetchall()
                current = settings_from(row | {"subjects": [p["name"] for p in picked]})
                saved = merge_settings(current, change, added, removed)
                values = profile_fields(saved) | {"reader_id": self.reader_id}
                conn.execute("""
                    UPDATE ie_mock.readers_v3 SET topics=%(topics)s, reading_level=%(reading_level)s,
                    briefing_minutes=%(briefing_minutes)s, briefing_story_count=%(briefing_story_count)s,
                    briefing_local_time=%(briefing_local_time)s WHERE reader_id=%(reader_id)s
                """, values)
                # A topic brings its own subjects through topic_tags_v3. Only direct picks are stored here.
                if saved.subjects != current.subjects:
                    tags = sorted(self.topics.tags_of([], saved.subjects))
                    conn.execute("DELETE FROM ie_mock.reader_tags_v3 WHERE reader_id=%s AND NOT tag=ANY(%s)",
                                 (self.reader_id, tags))
                    conn.execute("""INSERT INTO ie_mock.reader_tags_v3 (reader_id, tag)
                        SELECT %s, unnest(%s::text[]) ON CONFLICT DO NOTHING""", (self.reader_id, tags))
            self.profile.update(values)
        if removed:
            # Removing a subject cannot take it out of a topic the reader still follows.
            report["still_covered"] = {
                name: topics for name in removed["subjects"]
                if (topics := [t for t in saved.topics if self.topics.tag_for[name] in self.topics.topics.get(t, ())])
            }
        return report | {"preferences": public_profile(self.profile)["preferences"]}

    def request_topics(self, words):
        """Remember the subjects readers ask for that the list lacks. No reader is recorded."""
        if words:
            with psycopg.connect(self.dsn, connect_timeout=10) as conn:
                conn.execute("INSERT INTO ie_mock.interest_requests_v3 (words) SELECT unnest(%s::text[])", (words,))

    def follows(self):
        if self.local_follows is not None:
            return self.local_follows.copy()
        with psycopg.connect(self.dsn, connect_timeout=10) as conn:
            return dict(conn.execute("SELECT story_slug, last_seen_at FROM ie_mock.story_follows_v3 WHERE reader_id=%s",
                                     (self.reader_id,)).fetchall())

    def mark_briefing_read(self, cards):
        """Seeing an update in a briefing counts as reading it. Return whether any reading date moved."""
        follows = self.follows()
        moved = False
        for card in cards:
            story = card["story_slug"]
            if story not in follows or card["role"] not in ("update", "correction"):
                continue
            published = datetime.fromisoformat(card["published_at"])
            if follows[story] is None or published > follows[story]:
                follows[story] = published
                moved = True
                if not self.guest:
                    feed.mark_story_seen(self.dsn, self.reader_id, story, article_slug=card["slug"])
        if moved and self.guest:
            self.local_follows = follows
        return moved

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
            conn.execute("DELETE FROM ie_mock.story_follows_v3 WHERE reader_id=%s AND story_slug=%s",
                         (self.reader_id, change.story_slug))
        return {"status": "unfollowed"}
