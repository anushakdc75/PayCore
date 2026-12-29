import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = { title: "PayCore — Payments infrastructure", description: "A modern merchant payments and ledger dashboard." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
