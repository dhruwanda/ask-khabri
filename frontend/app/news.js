export const defaultPreferences = {
  topics: ['Delhi', 'Economy'], lengthMode: 'time', minutes: 5, storyCount: 5, level: 'Standard', time: '08:00',
};

export function findArticle(query, archive) {
  const words = new Set((query.toLowerCase().match(/[a-z0-9]+/g) ?? [])
    .filter((word) => word.length >= 3 && !['the', 'and', 'what', 'when', 'why', 'how', 'does', 'about', 'with'].includes(word)));
  let best = null;
  let highest = 0;
  for (const article of archive) {
    const terms = new Set([article.headline, article.story_title, article.summary, ...article.tags]
      .join(' ').toLowerCase().match(/[a-z0-9]+/g) ?? []);
    const score = [...words].filter((word) => terms.has(word)).length;
    if (score > highest) {
      highest = score;
      best = article;
    }
  }
  return best;
}
