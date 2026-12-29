"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "@/lib/session";

/** Cada persona empieza en la primera pantalla de su menú. */
export default function Home() {
  const router = useRouter();
  const { user } = useSession();
  useEffect(() => router.replace(user.screens[0]), [router, user]);
  return null;
}
