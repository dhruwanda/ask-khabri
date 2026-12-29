export const defaultPreferences = {
  topics: [], subjects: [], lengthMode: 'time', minutes: 5, storyCount: 5, level: 'Standard', time: '08:00',
};

// Reading levels were renamed. A guest's browser may still hold the earlier names.
export function currentLevel(level) {
  return { Plain: 'Simple', Technical: 'Professional' }[level] ?? level ?? defaultPreferences.level;
}
