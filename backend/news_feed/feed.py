"""Read the private ie_mock schema and assemble cards for the web app or WhatsApp chat."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from getpass import getpass
import json
from os import getenv, name as os_name
from pathlib import Path
import sys
from urllib.parse import quote

import psycopg
from psycopg.rows import dict_row

from .ranking import MAX_CANDIDATES, Article, Mode, Reader, rank_cards

_PROFILE_SQL = """
SELECT r.reading_level, r.briefing_minutes, r.last_visit_at, r.topics,
       ARRAY(SELECT t.tag FROM ie_mock.reader_interests_v3 t WHERE t.reader_id = r.reader_id) AS preferred_tags
FROM ie_mock.readers_v3 AS r
WHERE r.reader_id = %s
"""

# The latest reports, plus every report of a followed story so its history stays readable.
_CARDS_SQL = """
SELECT slug, story_slug, story_title, card_headline, section, role, record_type,
       published_at, editorial_priority, tags, summaries, questions,
       CASE WHEN %(body)s THEN (SELECT body FROM ie_mock.archive_articles_v3 a WHERE a.slug = c.slug) END AS body
FROM ie_mock.cards_v3 c
WHERE coalesce(c.revised_at,c.published_at) <= %(now)s
  AND (c.story_slug = ANY(%(followed)s) OR c.slug IN (
      SELECT slug FROM ie_mock.articles_v3 WHERE coalesce(revised_at,published_at) <= %(now)s
      ORDER BY published_at DESC, slug LIMIT %(latest)s))
ORDER BY c.published_at DESC, c.slug
"""

_FOLLOWS_SQL = """
SELECT story_slug, last_seen_at FROM ie_mock.story_follows_v3 WHERE reader_id = %s
"""


def card_questions(questions, level):
    return [{"question": q["question"], "answer": q["answers"][level], "evidence_id": q["evidence_id"]}
            for q in questions or []]


def follow_story(database_url: str, reader_id: str, story_slug: str) -> dict:
    """Save an explicitly requested follow without resetting an existing last-seen time."""
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        if connection.execute(_PROFILE_SQL, (reader_id,)).fetchone() is None:
            raise ValueError("Reader profile was not found in ie_mock.readers_v3")
        if not connection.execute(
            "SELECT 1 FROM ie_mock.stories_v3 WHERE slug = %s", (story_slug,)
        ).fetchone():
            raise ValueError("Story was not found. Use a story slug from the archive.")
        saved = connection.execute(
            """
            INSERT INTO ie_mock.story_follows_v3 (reader_id, story_slug, last_seen_at)
            VALUES (%s, %s, now())
            ON CONFLICT (reader_id, story_slug) DO NOTHING
            RETURNING last_seen_at
            """,
            (reader_id, story_slug),
        ).fetchone()

    return {"reader_id": reader_id, "story_slug": story_slug,
            "status": "following" if saved else "already_following"}


def mark_story_seen(
    database_url: str, reader_id: str, story_slug: str, *, seen_through: datetime | None = None,
    article_slug: str | None = None,
) -> dict:
    """Record an explicit catch-up. Never move the cutoff backwards or into the future."""
    if seen_through is not None and seen_through.utcoffset() is None:
        raise ValueError("seen_through needs a timezone")
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        if article_slug is not None:
            # Opening a report marks only eligible material from this story as read.
            article = connection.execute("""
                SELECT published_at FROM ie_mock.articles_v3
                WHERE slug=%s AND story_slug=%s AND role IN ('update','correction')
                  AND coalesce(revised_at,published_at)<=now()
            """, (article_slug, story_slug)).fetchone()
            if article is None:
                return {"status": "unchanged"}
            seen_through = article["published_at"]
        row = connection.execute(
            """
            UPDATE ie_mock.story_follows_v3
            SET last_seen_at = greatest(last_seen_at, least(coalesce(%s, now()), now()))
            WHERE reader_id = %s AND story_slug = %s
            RETURNING last_seen_at
            """,
            (seen_through, reader_id, story_slug),
        ).fetchone()
        if row is None:
            if article_slug is not None:
                return {"status": "unchanged"}
            raise ValueError("The reader does not follow this story")

    return {"reader_id": reader_id, "story_slug": story_slug,
            "last_seen_at": row["last_seen_at"].isoformat()}


def load_feed(
    database_url: str,
    reader_id: str,
    *,
    mode: Mode = "discover",
    minutes: int | None = None,
    story_count: int | None = None,
    previous_visit: datetime | None = None,
    preferred_tags: frozenset[str] | None = None,
    preferred_topics: list[str] | None = None,
    habit_tags: frozenset[str] = frozenset(),
    reading_level: str | None = None,
    followed_stories: dict[str, datetime | None] | None = None,
    include_catalogue: bool = False,
) -> dict:
    """Use a server-trusted reader ID. Keep previous_visit fixed during a live visit."""
    if previous_visit is not None and previous_visit.utcoffset() is None:
        raise ValueError("previous_visit needs a timezone")
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        now = connection.execute("SELECT transaction_timestamp() AS now").fetchone()["now"]
        profile = connection.execute(_PROFILE_SQL, (reader_id,)).fetchone()
        if profile is None:
            raise ValueError("Reader profile was not found in ie_mock.readers_v3")
        if followed_stories is None:
            follows = connection.execute(_FOLLOWS_SQL, (reader_id,)).fetchall() if mode == "briefing" else []
            followed_stories = {row["story_slug"]: row["last_seen_at"] for row in follows}
        rows = connection.execute(_CARDS_SQL, {
            "body": include_catalogue, "now": now, "latest": MAX_CANDIDATES, "followed": list(followed_stories),
        }).fetchall()

    reader = Reader(frozenset(profile["preferred_tags"]) if preferred_tags is None else preferred_tags,
                    reading_level or profile["reading_level"],
                    profile["briefing_minutes"], previous_visit or profile["last_visit_at"],
                    followed_stories,
                    # Sections share the names of the broad topics, so an Economy article matches Economy.
                    frozenset((profile["topics"] if preferred_tags is None else preferred_topics) or ()),
                    habit_tags)
    rows_by_slug = {row["slug"]: row for row in rows}
    articles = [
        Article(row["slug"], row["story_slug"], row["section"], row["published_at"],
                row["editorial_priority"], tuple(row["tags"]),
                row["card_headline"], row["summaries"][reader.reading_level], row["role"])
        for row in rows
    ]
    def article_card(article):
        row = rows_by_slug[article.slug]
        card = {
            "slug": article.slug,
            "story_slug": article.story_slug,
            "story_title": row["story_title"],
            "headline": article.headline,
            "summary": article.summary,
            "section": article.section,
            "role": row["role"],
            "record_type": row["record_type"],
            "published_at": article.published_at.isoformat(),
            "tags": list(article.tags),
            "questions": card_questions(row["questions"], reader.reading_level),
        }
        if include_catalogue:
            card["body"] = row["body"]
        return card

    ranking = rank_cards(articles, reader, now, mode=mode, minutes=minutes, story_count=story_count)
    cards = []
    for result in ranking:
        article = result.article
        cards.append({
            **article_card(article),
            "estimated_seconds": result.estimated_seconds,
            "ranking": {
                "score": result.score,
                "editorial_priority": article.editorial_priority,
                "recency_points": result.recency_points,
                "matching_interest": result.matching_interest,
                "reading_habit": result.reading_habit,
                "followed_update": result.followed_update,
                "reserved_follow_slot": result.reserved_follow_slot,
                "inclusion_reason": ("New update on a story you follow" if result.followed_update else None),
            },
        })
    output = {
        "reader_id": reader_id,
        "mode": mode,
        "reading_level": reader.reading_level,
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "budget_minutes": (
            reader.briefing_minutes if minutes is None else minutes
        ) if mode == "briefing" and story_count is None else None,
        "candidate_count": len(rows),
        "estimated_reading_seconds": sum(card["estimated_seconds"] for card in cards),
        "cards": cards,
    }
    if include_catalogue:
        output["archive"] = [article_card(article) for article in articles]
        output["following"] = {
            slug: seen.isoformat() if seen is not None else None for slug, seen in reader.followed_stories.items()
        }
        output["last_visit_at"] = reader.last_visit_at.isoformat() if reader.last_visit_at is not None else None
    return output


def read_local_pooler_uri():
    """Read the pooler address from the project directory, even when run elsewhere."""
    local_env = Path(__file__).resolve().parents[1] / ".env.local"
    if not local_env.is_file():
        return ""
    for line in local_env.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "SUPABASE_POOLER_URI":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            return value
    return ""


def read_password(prompt):
    # Python 3.11 does not support getpass(echo_char="*"). On Windows use
    # the console's key reader to show a mask instead of the typed character.
    if os_name != "nt" or not (sys.stdin.isatty() and sys.stderr.isatty()):
        return getpass(prompt)

    from msvcrt import getwch

    sys.stderr.write(prompt)
    sys.stderr.flush()
    characters = []
    try:
        while True:
            char = getwch()
            if char in ("\r", "\n"):
                return "".join(characters)
            if char == "\x03":
                raise KeyboardInterrupt
            if char in ("\x00", "\xe0"):
                getwch()  # Discard the second byte of a Windows special key.
            elif char == "\b":
                if characters:
                    characters.pop()
                    sys.stderr.write("\b \b")
            elif char.isprintable():
                characters.append(char)
                sys.stderr.write("*")
            sys.stderr.flush()
    finally:
        sys.stderr.write("\n")
        sys.stderr.flush()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reader", default="demo-web")
    parser.add_argument("--mode", choices=("discover", "briefing"), default="discover")
    parser.add_argument("--minutes", type=int)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--follow-story", metavar="SLUG", help="Save a follow for a story and exit")
    actions.add_argument("--mark-story-seen", metavar="SLUG", help="Mark a followed story as caught up")
    args = parser.parse_args()
    database_url = getenv("DATABASE_URL")
    if not database_url:
        database_url = (
            getenv("SUPABASE_POOLER_URI") or read_local_pooler_uri()
            or input("Paste the Supabase Session pooler URI with the password placeholder: ")
        ).strip()
        placeholder = next(
            (value for value in ("[YOUR-DATABASE-PASSWORD]", "[YOUR-PASSWORD]") if value in database_url),
            None,
        )
        if placeholder:
            password = read_password("Supabase project database password: ")
            if not password:
                parser.exit(1, "No database password entered.\n")
            database_url = database_url.replace(placeholder, quote(password, safe=""), 1)
        if database_url.startswith(("postgresql://", "postgres://")) and "sslmode=" not in database_url:
            database_url += ("&" if "?" in database_url else "?") + "sslmode=require"
    if not database_url:
        parser.exit(1, "No database connection string supplied.\n")
    try:
        if args.follow_story:
            output = follow_story(database_url, args.reader, args.follow_story)
        elif args.mark_story_seen:
            output = mark_story_seen(database_url, args.reader, args.mark_story_seen)
        else:
            output = load_feed(database_url, args.reader, mode=args.mode, minutes=args.minutes)
    except psycopg.OperationalError:
        parser.exit(1, "Could not connect. Check the Supabase URI, database password and project status.\n")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        parser.exit(1, "The database does not have the ie_mock archive. Check the project or installer.\n")
    except psycopg.errors.InsufficientPrivilege:
        parser.exit(1, "The database role cannot access ie_mock for this action. Use server-side database credentials.\n")
    except psycopg.Error:
        parser.exit(1, "The database could not complete the request. Check the connection string and ie_mock schema.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
