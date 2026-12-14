import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Gas Forecast",
  description: "Gaz iste'molini tahlil qilish va bashorat qilish platformasi",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="uz">
      <body>{children}</body>
    </html>
  );
}