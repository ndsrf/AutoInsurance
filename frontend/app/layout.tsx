import "@fontsource-variable/instrument-sans";
import "./globals.css";
import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Shell } from "@/components/shell";

export const metadata: Metadata = {
  title: "Portal de Seguros",
  description: "Underwriting, siniestros y pagos con agentes de IA. Entorno de demostración.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es">
      <body className="font-sans antialiased">
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
