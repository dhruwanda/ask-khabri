"""Dated reporting from the private mock archive. All searches are read-only."""

from typing import Annotated

import psycopg
from psycopg.rows import dict_row
from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from accounts import READING_LEVELS
from news_feed.feed import card_questions
from reader_actions import Arguments, Level, Slug

Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Terms = Annotated[list[Term], Field(max_length=8)]


class ArchiveSearch(Arguments):
    terms: Terms = Field(default_factory=list)
    story_slug: Slug | None = None
    as_of: AwareDatetime | None = None
    level: Level | None = None

    @model_validator(mode="after")
    def require_subject(self):
        if not self.terms and self.story_slug is None:
            raise ValueError("Supply a search term or a specific story.")
        return self


class ChangesQuery(Arguments):
    story_slug: Slug
    since: AwareDatetime | None = None


# The installer's find_passages() applies today's publication cutoff before its limit.
# For a historical question apply the requested cutoff inside the indexed search.
_HISTORICAL_HITS = """
    SELECT p.article_slug, p.search_text FROM ie_mock.archive_passages p, bounds b
    WHERE p.search_text @@ b.query AND p.published_at <= b.cutoff AND p.source_public_at <= b.cutoff
      AND coalesce(p.revised_at,p.published_at) <= b.cutoff
      AND (%(story)s::text IS NULL OR p.story_slug=%(story)s)
    ORDER BY ts_rank_cd(p.search_text,b.query) DESC, p.published_at DESC, p.citation_id LIMIT 12
"""
_CURRENT_HITS = "SELECT article_slug, search_text FROM ie_mock.find_passages(%(words)s, %(story)s)"

_ARTICLES = """
    WITH bounds AS (
        SELECT least(now(), coalesce(%(as_of)s::timestamptz, now())) AS cutoff,
               websearch_to_tsquery('english', %(words)s) AS query
    ), hits AS ({hits}), matches AS (
        SELECT c.slug, c.story_slug, c.story_title, c.archive_headline AS headline,
               c.subheadline, c.published_at, c.revised_at, c.event_on, c.role,
               c.summaries ->> %(level)s AS summary,
               to_tsvector('english', concat_ws(' ', c.archive_headline, c.subheadline, c.story_title,
                     c.story_slug, array_to_string(c.tags,' '))) AS metadata,
               coalesce((SELECT max(ts_rank_cd(h.search_text,b.query)) FROM hits h WHERE h.article_slug=c.slug),0) AS hit
        FROM ie_mock.cards c, bounds b
        WHERE coalesce(c.revised_at,c.published_at) <= b.cutoff
          AND (%(story)s::text IS NULL OR c.story_slug=%(story)s)
    )
    SELECT slug, story_slug, story_title, headline, subheadline, published_at, revised_at, event_on, role, summary
    FROM matches, bounds
    WHERE hit > 0 OR metadata @@ query OR %(words)s=''
    ORDER BY hit + ts_rank_cd(metadata,query) DESC, published_at DESC, slug LIMIT 4
"""

_PASSAGE_FIELDS = """
    p.citation_id, p.article_slug, p.story_slug, p.archive_headline AS headline, p.position,
    p.passage, p.published_at, p.revised_at, p.source_slug, p.source_label, p.source_type,
    p.source_public_at, a.event_on, a.role
"""


def passages_for(conn, articles, cutoff, query=""):
    if not articles:
        return []
    return conn.execute(f"""
        SELECT {_PASSAGE_FIELDS} FROM unnest(%s::text[]) WITH ORDINALITY selected(slug, idx)
        CROSS JOIN LATERAL (
            SELECT * FROM ie_mock.archive_passages v
            WHERE v.article_slug=selected.slug AND coalesce(v.revised_at,v.published_at) <= least(%s,now())
              AND v.source_public_at <= least(%s,now())
            ORDER BY ts_rank_cd(v.search_text,websearch_to_tsquery('english',%s)) DESC, v.position LIMIT 3
        ) p JOIN ie_mock.articles a ON a.slug=p.article_slug
        ORDER BY selected.idx,p.position
    """, ([a["slug"] for a in articles], cutoff, cutoff, query)).fetchall()


def search_archive(dsn, request, default_level="normal"):
    terms = list(dict.fromkeys(t.replace('"', ' ').strip() for t in request.terms))
    words = " OR ".join(f'"{term}"' for term in terms if term)
    if not words and request.story_slug is None:
        return {"articles": [], "passages": []}
    params = dict(story=request.story_slug, as_of=request.as_of, words=words,
                  level=READING_LEVELS.get(request.level, default_level))
    hits = _CURRENT_HITS if request.as_of is None else _HISTORICAL_HITS
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        articles = conn.execute(_ARTICLES.format(hits=hits), params).fetchall()
        passages = passages_for(conn, articles, request.as_of, words)
    return {"articles": articles, "passages": passages}


def story_for_article(dsn, article_slug):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        return conn.execute("""
            SELECT s.slug, s.title FROM ie_mock.articles a JOIN ie_mock.stories s ON s.slug=a.story_slug
            WHERE a.slug=%s AND coalesce(a.revised_at,a.published_at) <= now()
        """, (article_slug,)).fetchone()


def read_article(dsn, slug, level):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        article = conn.execute("""
            SELECT c.slug,c.story_slug,c.story_title,c.card_headline AS headline,c.section,c.role,c.is_mock,
                   c.published_at,c.summaries ->> %s AS summary,c.questions,b.body
            FROM ie_mock.cards c JOIN ie_mock.archive_articles b ON b.slug=c.slug
            WHERE c.slug=%s AND coalesce(c.revised_at,c.published_at)<=now()
        """, (READING_LEVELS[level], slug)).fetchone()
    if article:
        article["questions"] = card_questions(article["questions"], READING_LEVELS[level])
    return article


def read_passage(dsn, article_slug, position):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        return conn.execute(f"""
            SELECT {_PASSAGE_FIELDS} FROM ie_mock.archive_passages p JOIN ie_mock.articles a ON a.slug=p.article_slug
            WHERE p.article_slug=%s AND p.position=%s AND coalesce(p.revised_at,p.published_at)<=now()
              AND p.source_public_at<=now()
        """, (article_slug, position)).fetchone()


def what_changed(reader, request):
    cutoff = request.since or reader.follows().get(request.story_slug)
    if cutoff is None:
        return {"text": "There is no saved reading cutoff for this story. Which date should I start from?",
                "articles": [], "passages": []}
    with psycopg.connect(reader.dsn, row_factory=dict_row, connect_timeout=10) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        articles = conn.execute("""
            SELECT t.article_slug AS slug, t.story_slug, s.title AS story_title, t.card_headline AS headline,
                   a.summaries ->> %s AS summary, a.event_on, t.published_at, t.role
            FROM ie_mock.timeline t JOIN ie_mock.articles a ON a.slug=t.article_slug
            JOIN ie_mock.stories s ON s.slug=t.story_slug
            WHERE t.story_slug=%s AND t.material_change AND t.published_at>%s
              AND coalesce(a.revised_at,t.published_at)<=now()
            ORDER BY t.published_at DESC,t.article_slug LIMIT 12
        """, (reader.profile["reading_level"], request.story_slug, cutoff)).fetchall()
        passages = passages_for(conn, articles, None)
    text = ("Material developments since your cutoff." if articles
            else "The mock archive has no newer material update or correction for this story.")
    return {"text": text, "since": cutoff, "articles": articles, "passages": passages}

