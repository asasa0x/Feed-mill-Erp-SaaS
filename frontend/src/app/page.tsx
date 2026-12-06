"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

export default function HomePage() {
  const { session, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!session) {
      router.replace("/login");
    } else if (session.module === "accountant") {
      router.replace("/accountant");
    } else {
      router.replace("/admin");
    }
  }, [session, loading, router]);

  return (
    <div className="flex min-h-dvh items-center justify-center bg-slate-100">
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-4 text-sm font-medium text-slate-600 shadow-sm">
        Loading FeedMill ERP workspace...
      </div>
    </div>
  );
}
