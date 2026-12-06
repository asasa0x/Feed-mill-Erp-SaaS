"use client";

import React, { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { AppShell } from "@/components/AppShell";

export default function AuthenticatedAppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { session, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!session) {
      router.replace("/login");
      return;
    }
    // Enforce strict module & platform Super Admin route boundary in frontend (backend enforces independently)
    if (pathname.startsWith("/super-admin") && !session.is_platform_super_admin) {
      router.replace(session.module === "accountant" ? "/accountant" : "/admin");
    } else if (session.module === "accountant" && pathname.startsWith("/admin")) {
      router.replace("/accountant");
    } else if (session.module === "admin" && pathname.startsWith("/accountant")) {
      router.replace("/admin");
    }
  }, [session, loading, pathname, router]);

  if (loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-slate-100">
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-4 text-sm font-medium text-slate-600 shadow-sm">
          Verifying session and permissions...
        </div>
      </div>
    );
  }

  if (!session) return null;

  // Prevent unauthorized module screen mount during client redirect (backend enforces 403 independently)
  if (
    (pathname.startsWith("/super-admin") && !session.is_platform_super_admin) ||
    (session.module === "accountant" && pathname.startsWith("/admin")) ||
    (session.module === "admin" && pathname.startsWith("/accountant"))
  ) {
    return null;
  }

  return <AppShell>{children}</AppShell>;
}
