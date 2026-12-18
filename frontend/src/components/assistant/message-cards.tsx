import { AlertTriangle, Bus, CalendarX, CircleHelp, Hourglass, PhoneCall, ShieldAlert, Utensils } from "lucide-react";

import { Badge } from "@/components/ui/primitives";
import type { ChatMessage, MessagePayload, PlanAction } from "@/lib/types";
import { cn, formatDate } from "@/lib/utils";

const ACTION_ICON: Record<PlanAction["kind"], React.ElementType> = {
  "attendance.mark_absent": CalendarX,
  "transport.cancel_booking": Bus,
  "meal.cancel_reservation": Utensils,
};

function PlanCard({ payload }: { payload: Extract<MessagePayload, { type: "plan" }> }) {
  return (
    <div className="mt-3 overflow-hidden rounded-lg border border-border bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-2 px-4 py-2.5">
        <div className="text-sm font-semibold">
          Proposed changes · {payload.resident_name} · {formatDate(payload.service_date, { dateStyle: "medium" })}
        </div>
        <div className="flex gap-1.5">
          {payload.simulated && (
            <Badge tone="neutral" title="Produced by the free deterministic mock model, not a real LLM">
              Simulated model
            </Badge>
          )}
          <Badge tone="warning">
            <Hourglass className="size-3" aria-hidden /> Awaiting approval
          </Badge>
        </div>
      </div>
      <ul className="divide-y divide-border">
        {payload.actions.map((a) => {
          const Icon = ACTION_ICON[a.kind] ?? CalendarX;
          return (
            <li key={a.action_id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <Icon className="size-4 shrink-0 text-primary" aria-hidden />
              <span className="flex-1">{a.label}</span>
              <span className="text-xs text-muted">{a.agent}</span>
            </li>
          );
        })}
      </ul>
      {payload.incomplete_agents.length > 0 && (
        <p className="flex items-center gap-2 border-t border-border bg-warning/8 px-4 py-2 text-sm text-warning">
          <AlertTriangle className="size-4" aria-hidden />
          Not checked: {payload.incomplete_agents.join(", ")}. These parts are not included.
        </p>
      )}
      <p className="border-t border-border px-4 py-2 text-xs text-muted">
        Plan v{payload.plan_version} · fingerprint {payload.plan_hash.slice(0, 10)} · Nothing has been changed. Approve,
        modify or reject controls arrive in Phase 3.
      </p>
    </div>
  );
}

function HandoffCard({ payload }: { payload: Extract<MessagePayload, { type: "handoff" }> }) {
  if (payload.emergency) {
    return (
      <div role="alert" className="mt-3 flex items-center gap-3 rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-danger">
        <PhoneCall className="size-6 shrink-0" aria-hidden />
        <div>
          <p className="text-lg font-semibold">Emergency? Call 911 now.</p>
          <p className="text-sm">A care coordinator has also been alerted.</p>
        </div>
      </div>
    );
  }
  return (
    <div className="mt-3 flex items-center gap-2 text-sm text-muted">
      <ShieldAlert className="size-4" aria-hidden />
      {payload.category === "clinical" ? "Passed to a care coordinator" : "Outside what the assistant can do"}
    </div>
  );
}

export function MessageBubble({ message }: { message: ChatMessage }) {
  const mine = message.role === "user";
  const payload = message.payload;
  return (
    <li className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[85%] rounded-2xl px-4 py-3",
          mine ? "rounded-br-sm bg-primary text-primary-fg" : "rounded-bl-sm border border-border bg-surface",
        )}
      >
        {payload?.type === "clarification" && (
          <span className="mb-1 flex items-center gap-1.5 text-xs font-medium text-primary">
            <CircleHelp className="size-3.5" aria-hidden /> Question for you
          </span>
        )}
        <p className="whitespace-pre-line leading-relaxed">{message.content}</p>
        {payload?.type === "plan" && <PlanCard payload={payload} />}
        {payload?.type === "handoff" && <HandoffCard payload={payload} />}
      </div>
    </li>
  );
}
