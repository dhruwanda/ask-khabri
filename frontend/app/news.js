export const defaultPreferences = {
  topics: [], subjects: [], lengthMode: 'time', minutes: 5, storyCount: 5, level: 'Standard', time: '08:00',
};

// Reading levels were renamed. A guest's browser may still hold the earlier names.
export function currentLevel(level) {
  return { Plain: 'Simple', Technical: 'Professional' }[level] ?? level ?? defaultPreferences.level;
}

// Articles are stored as short paragraphs. Show three or four together, spread evenly, without changing what is stored.
export function readingParagraphs(body) {
  const stored = body.split('\n\n');
  const blocks = Math.ceil(stored.length / 4);
  return Array.from({ length: blocks }, (_, i) =>
    stored.slice(Math.ceil(i * stored.length / blocks), Math.ceil((i + 1) * stored.length / blocks)).join(' '));
}
