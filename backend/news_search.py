"""Dated reporting from the private demo archive. All searches are read-only."""

import logging
from typing import Annotated
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from accounts import READING_LEVELS
from news_feed.feed import card_questions
from reader_actions import Arguments, Level, Slug

logger = logging.getLogger("uvicorn.error.khabri.search")
# How long a search waits for the question's meaning before it goes on with words alone.
MEANING_WAIT_MS = 2500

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


# How to read the evidence list on each passage. Shared by chat and claim checks.
EVIDENCE_RULES = """Each passage has an evidence list. Every row gives a status, the source, and sometimes the
speaker and what part of the passage it covers (says). Without says, the row covers the whole passage.
confirmed: the source establishes it. You may state it as fact.
claimed: someone says it and it is not verified. Always name who says it. Never state it as fact, however
often it is repeated.
disputed: accounts conflict. Give both sides and do not choose between them.
not_known: the reporting says this is still open. Say it is not known yet. It is not a no.
When one passage has several rows, apply each status only to its own part.
Older reports are never edited after later developments. Within one story_slug, the newest report that
addresses the point decides. newest_in_story marks the latest one. A newer report that does not address the
point changes nothing."""

# Without the question's meaning: find_articles_v3 returns reports sharing any word with the search, most shared words first.
# Weak matches are dropped. Each story then also brings its latest reports, newest first,
# because a claim in an older report may have been settled since. When browsing, background
# pieces follow the updates they explain.
_BY_WORDS = """
        SELECT * FROM hits WHERE %(tags)s::text[] IS NULL
          AND (NOT %(every_word)s OR words_matched = length(to_tsvector('english', %(words)s)))"""
# With it: a report scores by its closest text (summary, saved question or paragraph), from 0 to 1, plus up
# to 0.05 for the share of the words it contains. A report with none of the words must be close in meaning.
# One added so recently that it has no stored meaning yet counts as 0.85, a typical fair match.
# Every report kept here has 1 word matched, so that the score alone decides the order below.
_BY_MEANING = """
        SELECT article_slug, story_slug, published_at, 1::bigint AS words_matched, score FROM (
            SELECT s.*, max(score) OVER () AS best FROM (
                SELECT a.slug AS article_slug, a.story_slug, a.published_at, (coalesce(c.closeness, 0.85) + 0.05
                       * coalesce(h.words_matched,0) / greatest(1,length(to_tsvector('english', %(words)s))))::real AS score
                FROM ie_mock.articles_v3 a CROSS JOIN bounds LEFT JOIN hits h ON h.article_slug=a.slug
                LEFT JOIN (SELECT m.article_slug, 1-min(m.meaning OPERATOR(extensions.<=>) %(meaning)s::extensions.vector) AS closeness
                           FROM ie_mock.article_meanings_v3 m GROUP BY 1) c ON c.article_slug=a.slug
                WHERE coalesce(a.revised_at,a.published_at) <= cutoff AND (%(story)s::text IS NULL OR a.story_slug=%(story)s)
                  AND (h.article_slug IS NOT NULL OR c.closeness >= 0.84)
            ) s
        ) scored WHERE score >= best - CASE WHEN %(newest_first)s THEN 0.03 ELSE 0.05 END"""

_ARTICLES = """
    WITH bounds AS (
        SELECT least(now(), coalesce(%(as_of)s::timestamptz, now())) AS cutoff
    ), hits AS (
        SELECT h.* FROM bounds, ie_mock.find_articles_v3(%(words)s, %(story)s, cutoff, 50) h
    ), tagged AS (
        SELECT DISTINCT ON (a.story_slug) a.slug AS article_slug, a.story_slug, a.published_at, 1::bigint, 1::real
        FROM ie_mock.articles_v3 a, bounds WHERE coalesce(a.revised_at,a.published_at) <= cutoff
          AND EXISTS (SELECT 1 FROM ie_mock.article_tags_v3 t WHERE t.article_slug=a.slug AND t.tag=ANY(%(tags)s))
        ORDER BY a.story_slug, a.published_at DESC
    ), found AS ({found}
        UNION ALL SELECT * FROM tagged
    ), relevant AS (
        SELECT * FROM found
        WHERE words_matched >= (SELECT max(words_matched) FROM found) * CASE WHEN %(newest_first)s THEN 1 ELSE 0.5 END
        ORDER BY CASE WHEN %(newest_first)s THEN published_at END DESC, words_matched DESC, score DESC, published_at DESC
        LIMIT CASE WHEN %(newest_first)s THEN 5 ELSE 4 END
    ), stories AS (
        SELECT story_slug, row_number() OVER (ORDER BY CASE WHEN %(newest_first)s THEN max(published_at) END DESC,
                   max(words_matched) DESC, max(score) DESC, story_slug) AS place
        FROM relevant GROUP BY story_slug
        UNION SELECT %(story)s, 1 WHERE %(story)s::text IS NOT NULL
    ), reports AS (
        SELECT a.slug, s.place, row_number() OVER (PARTITION BY a.story_slug ORDER BY a.published_at DESC, a.slug) AS age,
               EXISTS (SELECT 1 FROM relevant m WHERE m.article_slug=a.slug) AS matched
        FROM (SELECT story_slug, min(place) AS place FROM stories GROUP BY story_slug) s
        JOIN ie_mock.articles_v3 a USING (story_slug), bounds
        WHERE coalesce(a.revised_at,a.published_at) <= cutoff
    )
    SELECT c.slug, c.story_slug, c.story_title, c.archive_headline AS headline, c.subheadline,
           c.published_at, c.revised_at, c.event_on, c.role, c.summaries ->> %(level)s AS summary,
           r.age = 1 AS newest_in_story
    FROM reports r JOIN ie_mock.cards_v3 c USING (slug)
    WHERE r.matched OR r.age <= CASE WHEN %(story)s::text IS NOT NULL THEN 4 WHEN r.place <= 2 THEN 2 ELSE 1 END
    ORDER BY r.place, %(newest_first)s AND c.role IN ('context','companion'), c.published_at DESC, c.slug LIMIT 7
"""

_PASSAGE_FIELDS = """
    p.citation_id, p.article_slug, p.story_slug, p.archive_headline AS headline, p.position,
    p.passage, p.published_at, p.revised_at, p.source_slug, p.source_label, p.source_type,
    p.source_public_at, p.evidence, a.event_on, a.role
"""


def _words_are_enough(conn, params):
    """For "any news on Bangladesh?", reports containing every word are the right list, newest first."""
    return conn.execute("""
        SELECT 1 FROM ie_mock.find_articles_v3(%(words)s, %(story)s, coalesce(%(as_of)s::timestamptz, now()), 1)
        WHERE words_matched = length(to_tsvector('english', %(words)s))""", params).fetchone() is not None


def question_meaning(conn, words):
    """The question as 384 numbers, from Supabase's built-in model. None if it is slow or down: words still work."""
    try:
        with conn.transaction():
            row = conn.execute("SELECT meaning::text FROM ie_mock.text_meanings_v3(ARRAY[%s::text], %s)",
                               (words, MEANING_WAIT_MS)).fetchone()
        return row and row["meaning"]
    except psycopg.Error as exc:
        # The message could hold the reader's words. Log only the type.
        logger.warning("Search by meaning is unavailable (%s). Using words alone.", type(exc).__name__)
        return None


def passages_for(conn, articles, cutoff, query="", *, each=3, meaning=None):
    if not articles:
        return []
    # Rank by any shared word. With no words, the opening paragraphs come first.
    rank, close = "ts_rank_cd(v.search_text,q)", ""
    if meaning:
        # The closest paragraphs in meaning, plus up to 0.05 for the share of the words each contains.
        rank = """coalesce(1-(m.meaning OPERATOR(extensions.<=>) %(meaning)s::extensions.vector), 0.85) + 0.05 * (
                SELECT count(*) FROM unnest(tsvector_to_array(to_tsvector('english',%(query)s))) word
                WHERE word=ANY(tsvector_to_array(v.search_text))) / greatest(1,length(to_tsvector('english',%(query)s)))"""
        close = """LEFT JOIN ie_mock.article_meanings_v3 m
                ON m.article_slug=v.article_slug AND m.kind='passage' AND m.position=v.position"""
    return conn.execute(f"""
        WITH question AS (SELECT replace(plainto_tsquery('english',%(query)s)::text,' & ',' | ')::tsquery AS q)
        SELECT {_PASSAGE_FIELDS} FROM unnest(%(slugs)s::text[]) WITH ORDINALITY selected(slug, idx)
        CROSS JOIN LATERAL (
            SELECT v.* FROM question CROSS JOIN ie_mock.archive_passages_v3 v {close}
            WHERE v.article_slug=selected.slug AND coalesce(v.revised_at,v.published_at) <= least(%(cutoff)s,now())
              AND v.source_public_at <= least(%(cutoff)s,now())
            ORDER BY {rank} DESC, v.position LIMIT %(each)s
        ) p JOIN ie_mock.articles_v3 a ON a.slug=p.article_slug
        ORDER BY selected.idx,p.position
    """, dict(query=query, slugs=[a["slug"] for a in articles], cutoff=cutoff, each=each, meaning=meaning)).fetchall()


def search_archive(dsn, request, default_level="standard", *, tags=None, every_word=False, newest_first=False, size=(7, 3)):
    """Search by meaning and words together, or list the latest report of each story carrying one of the tags.

    With every_word, a report must contain all the words, so meaning plays no part. It plays none in a newest
    first list either, unless no report contains all the words."""
    words = " ".join(dict.fromkeys(request.terms))
    params = dict(story=request.story_slug, as_of=request.as_of, words=words, tags=tags, every_word=every_word,
                  newest_first=newest_first, level=READING_LEVELS.get(request.level, default_level))
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True) as conn:
        by_words = not words or tags or every_word or (newest_first and _words_are_enough(conn, params))
        params["meaning"] = None if by_words else question_meaning(conn, words)
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            ranking = _ARTICLES.format(found=_BY_MEANING if params["meaning"] else _BY_WORDS)
            articles = conn.execute(ranking, params).fetchall()[:size[0]]
            passages = passages_for(conn, articles, request.as_of, words, each=size[1], meaning=params["meaning"])
    return {"articles": articles, "passages": passages}


def reports_for_model(articles, passages, *, summaries=False):
    """Nest passages under their report, with the status and source of each fact."""
    reports = []
    for row in articles:
        report = {k: row[k] for k in ("slug", "story_slug", "story_title", "headline", "role", "published_at",
                                      "event_on", "revised_at", "newest_in_story") if row.get(k) is not None}
        if summaries:
            report["summary"] = row["summary"]
        report["passages"] = [
            {"citation_id": p["citation_id"], "passage": p["passage"],
             "evidence": [{k: e[k] for k in ("status", "source", "speaker", "says") if k in e} for e in p["evidence"]]}
            for p in passages if p["article_slug"] == row["slug"]
        ]
        reports.append(report)
    return reports


def story_for_article(dsn, article_slug):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        return conn.execute("""
            SELECT s.slug, s.title, a.slug AS article_slug, a.archive_headline AS article_headline
            FROM ie_mock.articles_v3 a JOIN ie_mock.stories_v3 s ON s.slug=a.story_slug
            WHERE a.slug=%s AND coalesce(a.revised_at,a.published_at) <= now()
        """, (article_slug,)).fetchone()


def whole_article(dsn, slug, level):
    """One article with every passage in order, in the shape of a search result."""
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        article = conn.execute("""
            SELECT c.slug, c.story_slug, c.story_title, c.archive_headline AS headline, c.published_at, c.revised_at,
                   c.event_on, c.role, c.summaries ->> %s AS summary, c.questions
            FROM ie_mock.cards_v3 c WHERE c.slug=%s AND coalesce(c.revised_at,c.published_at) <= now()
        """, (level, slug)).fetchone()
        if article is None:
            return None
        passages = conn.execute(f"""
            SELECT {_PASSAGE_FIELDS} FROM ie_mock.archive_passages_v3 p JOIN ie_mock.articles_v3 a ON a.slug=p.article_slug
            WHERE p.article_slug=%s AND p.source_public_at <= now() ORDER BY p.position
        """, (slug,)).fetchall()
    questions = [q["question"] for q in article.pop("questions") or []]
    return {"articles": [article], "passages": passages, "questions": questions}


def read_article(dsn, slug, level):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        article = conn.execute("""
            SELECT c.slug,c.story_slug,c.story_title,c.card_headline AS headline,c.section,c.role,c.record_type,
                   c.published_at,c.summaries ->> %s AS summary,c.questions,b.body
            FROM ie_mock.cards_v3 c JOIN ie_mock.archive_articles_v3 b ON b.slug=c.slug
            WHERE c.slug=%s AND coalesce(c.revised_at,c.published_at)<=now()
        """, (READING_LEVELS[level], slug)).fetchone()
    if article:
        article["questions"] = card_questions(article["questions"], READING_LEVELS[level])
    return article


def read_passage(dsn, article_slug, position):
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        return conn.execute(f"""
            SELECT {_PASSAGE_FIELDS} FROM ie_mock.archive_passages_v3 p JOIN ie_mock.articles_v3 a ON a.slug=p.article_slug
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
            FROM ie_mock.timeline_v3 t JOIN ie_mock.articles_v3 a ON a.slug=t.article_slug
            JOIN ie_mock.stories_v3 s ON s.slug=t.story_slug
            WHERE t.story_slug=%s AND t.material_change AND t.published_at>%s
              AND coalesce(a.revised_at,t.published_at)<=now()
            ORDER BY t.published_at DESC,t.article_slug LIMIT 12
        """, (reader.profile["reading_level"], request.story_slug, cutoff)).fetchall()
        passages = passages_for(conn, articles, None, each=2)
        latest = None if articles else conn.execute("""
            SELECT a.slug, a.story_slug, s.title AS story_title, a.card_headline AS headline,
                   a.summaries ->> %s AS summary, a.published_at, a.role
            FROM ie_mock.articles_v3 a JOIN ie_mock.stories_v3 s ON s.slug=a.story_slug
            WHERE a.story_slug=%s AND coalesce(a.revised_at,a.published_at)<=now()
            ORDER BY a.published_at DESC,a.slug LIMIT 1
        """, (reader.profile["reading_level"], request.story_slug)).fetchone()
    result = {"text": "Material developments since your cutoff.", "since": cutoff, "articles": articles,
              "passages": passages}
    if not articles:
        result["text"] = "There is no newer update on this story."
    if latest:
        published = latest["published_at"].astimezone(ZoneInfo("Asia/Kolkata"))
        result["text"] += f" The most recent report is “{latest['headline']}”, from {published.day} {published:%b %Y}."
        result["latest"] = latest
    return result

