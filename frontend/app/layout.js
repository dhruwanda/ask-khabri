import '@fontsource/dm-sans/latin-400.css';
import '@fontsource/dm-sans/latin-400-italic.css';
import '@fontsource/dm-sans/latin-500.css';
import '@fontsource/dm-sans/latin-600.css';
import '@fontsource/dm-sans/latin-600-italic.css';
import '@fontsource/dm-sans/latin-700.css';
import './styles.css';

export const metadata = {
  title: 'ask Khabri',
  description: 'A daily briefing and a place to ask what happened.',
};

export const viewport = { interactiveWidget: 'resizes-content' };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
