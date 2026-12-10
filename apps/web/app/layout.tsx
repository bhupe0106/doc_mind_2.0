import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: {
    default: "DocMind AI 2.0 — Document intelligence with grounded answers",
    template: "%s · DocMind AI",
  },
  description:
    "Upload documents, ask questions and get citation-backed answers from a hybrid RAG pipeline. Summaries, comparisons, quizzes and analytics in one workspace.",
  applicationName: "DocMind AI 2.0",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: "#4f46e5",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
