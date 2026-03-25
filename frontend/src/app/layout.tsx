import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Real-time Voice AI",
  description: "Groq Whisper + Llama 3.3 + TTS voice assistant",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi" className="dark">
      <body className="antialiased">{children}</body>
    </html>
  );
}
