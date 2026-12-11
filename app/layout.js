import './styles.css';

export const metadata = {
  title: 'Ask Khabri',
  description: 'Ask Khabri deployment test',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
