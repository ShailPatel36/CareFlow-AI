"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/app-shell";
import { Alert, Skeleton } from "@/components/ui/primitives";
import { useSession } from "@/hooks/use-session";
import { ApiError } from "@/lib/api";

/**
 * Client-side guard for UX only. Real enforcement is server-side: every API call is
 * authenticated and authorized by FastAPI, so bypassing this guard exposes no data.
 */
export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  const { data: user, error, isPending } = useSession();
  const router = useRouter();
  const unauthenticated = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (unauthenticated) router.replace("/login");
  }, [unauthenticated, router]);

  if (user) return <AppShell user={user}>{children}</AppShell>;

  if (error && !unauthenticated) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <Alert>{error.message}</Alert>
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh items-center justify-center" aria-busy={isPending}>
      <Skeleton className="h-8 w-48" />
    </div>
  );
}
