"""Order Discover cards or fit distinct stories into a briefing."""

from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from math import ceil
from typing import Literal

MAX_CANDIDATES = 50
Mode = Literal["discover", "briefing"]


@dataclass(frozen=True)
class Reader:
    preferred_tags: frozenset[str]
    reading_level: str
    briefing_minutes: int
    last_visit_at: datetime | None
    followed_stories: dict[str, datetime | None] = field(default_factory=dict)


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
    new_since_visit: bool
    matching_interest: bool
    estimated_seconds: int
    followed_update: bool = False
    reserved_follow_slot: bool = False

    @property
    def base_score(self):
        return self.article.editorial_priority + self.recency_points

    @property
    def score(self):
        return self.base_score + 0.5 * self.new_since_visit + self.matching_interest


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

    cards = []
    for article in recent:
        age = now - article.published_at
        recency = next((points for days, points in ((1, 2.0), (3, 1.0), (7, 0.5))
                        if age <= timedelta(days=days)), 0.0)
        word_count = len(article.headline.split()) + len(article.summary.split())
        estimated_seconds = max(30, ceil(word_count / 200 * 60))
        if budget_seconds is not None and estimated_seconds > budget_seconds:
            continue
        followed_since = reader.followed_stories.get(article.story_slug) or reader.last_visit_at
        cards.append(RankedCard(
            article=article,
            recency_points=recency,
            new_since_visit=bool(reader.last_visit_at and article.published_at > reader.last_visit_at),
            matching_interest=bool(reader.preferred_tags.intersection(article.tags)),
            estimated_seconds=estimated_seconds,
            followed_update=(
                article.story_slug in reader.followed_stories
                and followed_since is not None
                and article.role in ("update", "correction")
                and article.published_at > followed_since
            ),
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
