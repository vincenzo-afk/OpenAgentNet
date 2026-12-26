import "./globals.css";

export const metadata = {
  title: "InterAgent Protocol Dashboard",
  description: "Agent registry and network dashboard for the InterAgent Protocol protocol",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
