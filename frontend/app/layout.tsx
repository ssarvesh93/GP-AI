import "@fontsource-variable/atkinson-hyperlegible-next";
import type { Metadata, Viewport } from "next";
import { GateNotice } from "@/components/gate-notice";
import { ToastProvider } from "@/components/ui";
import "./globals.css";

export const metadata: Metadata = { title: { default: "GP-AI", template: "%s | GP-AI" }, description: "Clinical copilot for general physicians", robots: { index: false } };
export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover", themeColor: "#ffffff" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en-IN"><body><ToastProvider>{children}</ToastProvider><GateNotice /></body></html>;
}
