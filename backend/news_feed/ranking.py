"""Order Discover cards or fit distinct stories into a briefing."""

from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from math import ceil
from typing import Literal

MAX_CANDIDATES = 50
# Chosen topics add 1 point. A reading habit only settles near ties, so briefings are not tuned to clicks.
HABIT_POINTS = 0.1
Mode = Literal["discover", "briefing"]


@dataclass(frozen=True)
class Reader:
    preferred_tags: frozenset[str]
    reading_level: str
    briefing_minutes: int
    last_visit_at: datetime | None
    followed_stories: dict[str, datetime | None] = field(default_factory=dict)
    preferred_sections: frozenset[str] = frozenset()
    habit_tags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Article:
    slug: str
    story_slug: str
    section: str
    published_at: datetime
    editorial_priority: int
    tags: tuple[str, ...]
    headline: str
    summary: str
    role: str = "opening"


@dataclass(frozen=True)
class RankedCard:
    article: Article
    recency_points: float
    matching_interest: bool
    estimated_seconds: int
    followed_update: bool = False
    reserved_follow_slot: bool = False
    reading_habit: bool = False

    @property
    def base_score(self):
        return self.article.editorial_priority + self.recency_points

    @property
    def score(self):
        return self.base_score + self.matching_interest + HABIT_POINTS * self.reading_habit


def _is_unread_update(article, reader):
    if article.story_slug not in reader.followed_stories or article.role not in ("update", "correction"):
        return False
    since = reader.followed_stories[article.story_slug] or reader.last_visit_at
    return since is not None and article.published_at > since


def rank_cards(
    articles: list[Article],
    reader: Reader,
    now: datetime,
    *,
    mode: Mode = "discover",
    minutes: int | None = None,
    story_count: int | None = None,
) -> list[RankedCard]:
    """Rank the 50 latest cards and any older ones of followed stories. Only briefings deduplicate whole stories."""
    if mode not in ("discover", "briefing"):
        raise ValueError("Use discover or briefing")
    if minutes is not None and (mode != "briefing" or minutes <= 0):
        raise ValueError("An explicit reading budget must be positive and is for briefings only")
    if story_count is not None and (mode != "briefing" or minutes is not None or story_count <= 0):
        raise ValueError("Use a positive story count as the only limit for a briefing")

    budget_seconds = (
        60 * (reader.briefing_minutes if minutes is None else minutes)
        if mode == "briefing" and story_count is None else None
    )
    recent = sorted(
        (article for article in articles if article.published_at <= now),
        key=lambda article: (-article.published_at.timestamp(), article.slug),
    )
    recent = [article for place, article in enumerate(recent)
              if place < MAX_CANDIDATES or article.story_slug in reader.followed_stories]

    if mode == "briefing":
        # A followed story competes with its newest unread update, or else its newest report if that is
        # still recent. An older report must not return because it was given a higher priority.
        chosen = {}
        for place, article in enumerate(recent):
            story = article.story_slug
            if story in reader.followed_stories:
                unread = _is_unread_update(article, reader)
                if (unread and not chosen.get(story, (None, False))[1]) or (story not in chosen and place < MAX_CANDIDATES):
                    chosen[story] = (article, unread)
        recent = [article for article in recent if article.story_slug not in reader.followed_stories
                  or chosen.get(article.story_slug, (None,))[0] is article]

    cards = []
    for article in recent:
        age = now - article.published_at
        recency = next((points for days, points in ((1, 2.0), (3, 1.0), (7, 0.5))
                        if age <= timedelta(days=days)), 0.0)
        word_count = len(article.headline.split()) + len(article.summary.split())
        estimated_seconds = max(30, ceil(word_count / 200 * 60))
        if budget_seconds is not None and estimated_seconds > budget_seconds:
            continue
        cards.append(RankedCard(
            article=article,
            recency_points=recency,
            matching_interest=(article.section in reader.preferred_sections
                               or bool(reader.preferred_tags.intersection(article.tags))),
            estimated_seconds=estimated_seconds,
            followed_update=_is_unread_update(article, reader),
            # Once per article, however many of its tags are habits.
            reading_habit=bool(reader.habit_tags.intersection(article.tags)),
        ))
    if not cards:
        return []

    # Preserve the same editorial lead even when two readers have different interests.
    lead = min(cards, key=lambda card: (
        -card.base_score, -card.article.published_at.timestamp(), card.article.slug
    ))
    remaining = sorted((card for card in cards if card != lead), key=lambda card: (
        -card.score, -card.article.published_at.timestamp(), card.article.slug
    ))
    ranked = [lead]
    if mode == "briefing":
        if not lead.followed_update and story_count != 1:
            # Reserve one slot only when an unseen material update fits beside the lead.
            space = None if budget_seconds is None else budget_seconds - lead.estimated_seconds
            reserved = next((card for card in remaining if card.followed_update
                             and card.article.story_slug != lead.article.story_slug
                             and (space is None or card.estimated_seconds <= space)), None)
            if reserved is not None:
                ranked.append(replace(reserved, reserved_follow_slot=True))
        chosen_stories = {card.article.story_slug for card in ranked}
        distinct_cards = []
        for card in remaining:
            if card.article.story_slug not in chosen_stories:
                distinct_cards.append(card)
                chosen_stories.add(card.article.story_slug)
        remaining = distinct_cards
    section_counts = Counter(card.article.section for card in ranked)

    while remaining:
        next_card = remaining[0]
        used_section_twice = len(ranked) < 5 and section_counts[next_card.article.section] >= 2
        repeats_story = next_card.article.story_slug == ranked[-1].article.story_slug
        if used_section_twice or repeats_story:
            for candidate in remaining[1:]:
                if next_card.score - candidate.score > 1:
                    break
                if len(ranked) < 5 and section_counts[candidate.article.section] >= 2:
                    continue
                if candidate.article.story_slug != ranked[-1].article.story_slug:
                    next_card = candidate
                    break
        remaining.remove(next_card)
        ranked.append(next_card)
        section_counts[next_card.article.section] += 1

    if budget_seconds is None:
        return ranked[:story_count]

    seconds_left = budget_seconds
    briefing = []
    for card in ranked:
        if card.estimated_seconds <= seconds_left:
            briefing.append(card)
            seconds_left -= card.estimated_seconds
    return briefing
