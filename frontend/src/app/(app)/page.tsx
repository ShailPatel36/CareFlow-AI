"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, CheckSquare, ShieldCheck, Users } from "lucide-react";
import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { useSession } from "@/hooks/use-session";
import { get } from "@/lib/api";
import type { ResidentSummary } from "@/lib/types";

export default function OverviewPage() {
  const { data: user } = useSession();
  const residents = useQuery({ queryKey: ["residents", ""], queryFn: () => get<ResidentSummary[]>("/residents") });

  return (
    <>
      <PageHeader
        title={`Welcome, ${user?.full_name.split(" ")[0] ?? ""}`}
        description="CareFlow coordinates attendance, transport, meals, caregivers and activities through specialist AI agents, with a human approving every change."
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-2">
              <Users className="size-4" aria-hidden /> Residents you can access
            </CardDescription>
            {residents.isPending ? (
              <Skeleton className="h-9 w-16" />
            ) : (
              <p className="text-3xl font-semibold tabular-nums">{residents.data?.length ?? "–"}</p>
            )}
          </CardHeader>
          <CardContent>
            <Button asChild variant="ghost" size="sm" className="-ml-3">
              <Link href="/residents">
                View residents <ArrowRight aria-hidden />
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-2">
              <ShieldCheck className="size-4" aria-hidden /> Access model
            </CardDescription>
            <CardTitle>Server-enforced, role-based</CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted">
            Every request is authorized by the API. Family members only ever see residents linked to them.
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-2">
              <CheckSquare className="size-4" aria-hidden /> Workflow metrics
            </CardDescription>
            <CardTitle className="flex items-center gap-2">
              Not measured yet <Badge>Phase 5</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted">
            Success rates, latency and cost charts will show real telemetry once agent workflows run. No sample numbers
            are shown in their place.
          </CardContent>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Bot className="size-5 text-primary" aria-hidden /> How a request flows
          </CardTitle>
          <CardDescription>The design you will see in action from Phase 2 onwards.</CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="grid gap-3 text-sm md:grid-cols-5">
            {[
              ["Understand", "Supervisor reads the request, identifies the resident and date, and asks if anything is missing."],
              ["Check", "Attendance, transport and meal agents look up real records in parallel."],
              ["Verify", "A verifier agent and deterministic business rules review the combined plan."],
              ["Approve", "You see exactly what will change and approve, modify, reject or escalate."],
              ["Execute", "The backend applies each change, records the real outcome and reports it honestly."],
            ].map(([step, text], i) => (
              <li key={step} className="rounded-lg bg-surface-2 p-3">
                <span className="text-xs font-semibold text-primary">Step {i + 1}</span>
                <p className="font-medium">{step}</p>
                <p className="mt-1 text-muted">{text}</p>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </>
  );
}
