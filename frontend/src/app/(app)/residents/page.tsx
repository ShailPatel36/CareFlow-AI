"use client";

import { useQuery } from "@tanstack/react-query";
import { Accessibility, ChevronRight, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Alert, Badge, Card, Input, Skeleton } from "@/components/ui/primitives";
import { get } from "@/lib/api";
import { LANGUAGE_LABELS, type ResidentSummary } from "@/lib/types";

export default function ResidentsPage() {
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query.trim());
  const residents = useQuery({
    queryKey: ["residents", q],
    queryFn: () => get<ResidentSummary[]>(`/residents${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  });

  return (
    <>
      <PageHeader title="Residents" description="Synthetic resident profiles you are authorized to view." />

      <div className="relative mb-4 max-w-sm">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
        <Input
          type="search"
          aria-label="Search residents by name"
          placeholder="Search by name"
          className="pl-9"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      {residents.error && <Alert>{residents.error.message}</Alert>}

      <Card className="overflow-hidden">
        {residents.isPending ? (
          <div className="flex flex-col gap-3 p-5">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : residents.data && residents.data.length > 0 ? (
          <ul className="divide-y divide-border">
            {residents.data.map((r) => (
              <li key={r.id}>
                <Link
                  href={`/residents/${r.id}`}
                  className="flex items-center gap-4 px-5 py-4 transition-colors hover:bg-surface-2"
                >
                  <span
                    aria-hidden
                    className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary-soft font-semibold text-primary"
                  >
                    {r.first_name[0]}
                    {r.last_name[0]}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">
                      {r.first_name} {r.last_name}
                    </span>
                    <span className="block text-sm text-muted">{r.service_area}</span>
                  </span>
                  <span className="hidden items-center gap-2 sm:flex">
                    {r.uses_wheelchair && (
                      <Badge tone="warning">
                        <Accessibility className="size-3" aria-hidden /> Wheelchair
                      </Badge>
                    )}
                    <Badge>{LANGUAGE_LABELS[r.preferred_language]}</Badge>
                  </span>
                  <ChevronRight className="size-4 text-muted" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="p-8 text-center text-muted">
            {q ? `No residents match “${q}”.` : "No residents are linked to your account."}
          </p>
        )}
      </Card>
    </>
  );
}
