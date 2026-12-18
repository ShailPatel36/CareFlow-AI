"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Bus, CalendarCheck, HeartPulse, Sparkles, Utensils } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { get } from "@/lib/api";
import { LANGUAGE_LABELS, type ResidentDetail, type ResidentSchedule } from "@/lib/types";
import { agencyDay, formatDate, formatTime, humanize } from "@/lib/utils";

type Tone = "neutral" | "primary" | "success" | "warning" | "danger";
const STATUS_TONE: Record<string, Tone> = {
  scheduled: "primary",
  booked: "primary",
  reserved: "primary",
  attended: "success",
  completed: "success",
  absent: "warning",
  cancelled: "neutral",
};

function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{humanize(status)}</Badge>;
}

function groupByDay(s: ResidentSchedule) {
  const days = new Map<string, { label: string; icon: React.ElementType; text: string; status: string }[]>();
  const add = (day: string, item: { label: string; icon: React.ElementType; text: string; status: string }) =>
    days.set(day, [...(days.get(day) ?? []), item]);

  s.attendance.forEach((a) =>
    add(a.service_date, { label: "Day center", icon: CalendarCheck, text: a.reason ?? "Attendance", status: a.status }),
  );
  s.transport.forEach((t) =>
    add(t.service_date, {
      label: humanize(t.direction),
      icon: Bus,
      text: `${t.vehicle_name} · ${formatTime(t.departs_at)}`,
      status: t.status,
    }),
  );
  s.meals.forEach((m) =>
    add(m.service_date, { label: humanize(m.meal_type), icon: Utensils, text: m.meal_name, status: m.status }),
  );
  s.activities.forEach((a) =>
    add(agencyDay(a.starts_at), {
      label: "Activity",
      icon: Sparkles,
      text: `${a.title} · ${formatTime(a.starts_at)}`,
      status: a.status,
    }),
  );
  s.caregiver_visits.forEach((v) =>
    add(agencyDay(v.starts_at), {
      label: "Caregiver visit",
      icon: HeartPulse,
      text: `${v.caregiver_name} · ${formatTime(v.starts_at)}–${formatTime(v.ends_at)}`,
      status: v.status,
    }),
  );
  return [...days.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export default function ResidentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const detail = useQuery({ queryKey: ["resident", id], queryFn: () => get<ResidentDetail>(`/residents/${id}`) });
  const schedule = useQuery({
    queryKey: ["resident", id, "schedule"],
    queryFn: () => get<ResidentSchedule>(`/residents/${id}/schedule`),
    enabled: detail.isSuccess,
  });

  const back = (
    <Button asChild variant="ghost" size="sm" className="-ml-3 mb-4">
      <Link href="/residents">
        <ArrowLeft aria-hidden /> All residents
      </Link>
    </Button>
  );

  if (detail.error) {
    return (
      <>
        {back}
        <Alert>{detail.error.message}</Alert>
      </>
    );
  }
  if (!detail.data) {
    return (
      <>
        {back}
        <Skeleton className="mb-6 h-10 w-64" />
        <Skeleton className="h-64" />
      </>
    );
  }

  const r = detail.data;
  const pref = r.meal_preferences;

  return (
    <>
      {back}
      <PageHeader
        title={`${r.first_name} ${r.last_name}`}
        description={`${r.service_area} · ${LANGUAGE_LABELS[r.preferred_language]} · born ${formatDate(r.date_of_birth)}`}
        actions={r.uses_wheelchair ? <Badge tone="warning">Wheelchair user</Badge> : undefined}
      />

      <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Documented meal needs</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              {pref ? (
                <>
                  <div className="flex flex-wrap gap-1.5">
                    {pref.diet_tags.length ? (
                      pref.diet_tags.map((t) => (
                        <Badge key={t} tone="success">
                          {humanize(t)}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-muted">No diet restrictions</span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {pref.allergy_restrictions.map((a) => (
                      <Badge key={a} tone="danger">
                        Allergy: {humanize(a)}
                      </Badge>
                    ))}
                  </div>
                  <p className="text-xs text-muted">Documented {formatDate(pref.documented_at)}</p>
                </>
              ) : (
                <p className="text-muted">No preferences documented.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Family contacts</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="flex flex-col gap-2 text-sm">
                {r.family_contacts.map((c) => (
                  <li key={c.user_id} className="flex items-center justify-between gap-2">
                    <span>
                      {c.full_name} <span className="text-muted">({c.relationship_label})</span>
                    </span>
                    {c.is_primary_contact && <Badge tone="primary">Primary</Badge>}
                  </li>
                ))}
                {r.family_contacts.length === 0 && <li className="text-muted">None on file.</li>}
              </ul>
              {r.mobility_notes && <p className="mt-4 text-sm text-muted">Mobility: {r.mobility_notes}</p>}
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Next 7 days</CardTitle>
          </CardHeader>
          <CardContent>
            {schedule.error && <Alert>{schedule.error.message}</Alert>}
            {schedule.isPending ? (
              <Skeleton className="h-64" />
            ) : schedule.data ? (
              <ol className="flex flex-col gap-5">
                {groupByDay(schedule.data).map(([day, items]) => (
                  <li key={day}>
                    <h3 className="mb-2 text-sm font-semibold">
                      {formatDate(day, { weekday: "long", month: "short", day: "numeric" })}
                    </h3>
                    <ul className="divide-y divide-border rounded-lg border border-border">
                      {items.map((it, i) => (
                        <li key={i} className="flex items-center gap-3 px-3 py-2.5 text-sm">
                          <it.icon className="size-4 shrink-0 text-muted" aria-hidden />
                          <span className="w-28 shrink-0 text-muted">{it.label}</span>
                          <span className="min-w-0 flex-1 truncate">{it.text}</span>
                          <StatusBadge status={it.status} />
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
                {groupByDay(schedule.data).length === 0 && <p className="text-muted">Nothing scheduled.</p>}
              </ol>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
