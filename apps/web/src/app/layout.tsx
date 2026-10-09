import type { Metadata } from "next";
import { AppQueryProvider } from "@/components/query-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "ai.finance — Market intelligence",
  description: "Evidence-first financial intelligence for Indian markets.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body><AppQueryProvider>{children}</AppQueryProvider></body>
    </html>
  );
}
