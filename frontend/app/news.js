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

// Shrink a picture to what the model reads in full detail (about 2.5 million pixels). It also drops the photo's location data.
export async function smallerImage(file) {
  const picture = await createImageBitmap(file);
  const { width, height } = picture;
  const scale = Math.min(1, Math.sqrt(2_500_000 / (width * height)), 8000 / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext('2d');
  context.fillStyle = '#fff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return canvas.toDataURL('image/jpeg', 0.88);
}
