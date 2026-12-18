import { Bot, CheckCircle2, CircleDashed, Loader2, MinusCircle, Wrench, XCircle } from "lucide-react";

import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/primitives";
import type { WorkflowEvent } from "@/lib/types";
import { cn, humanize } from "@/lib/utils";

type TaskView = {
  id: string;
  agent: string;
  description: string;
  dependsOn: string[];
  status: "waiting" | "running" | "succeeded" | "failed" | "skipped";
  tools: number;
  proposed: number;
  wave?: number;
};

function deriveTasks(events: WorkflowEvent[]): TaskView[] {
  const tasks = new Map<string, TaskView>();
  for (const e of events) {
    if (e.type === "plan_created") {
      tasks.clear();
      for (const t of e.tasks as { task_id: string; agent: string; description: string; depends_on: string[] }[]) {
        tasks.set(t.task_id, {
          id: t.task_id,
          agent: t.agent,
          description: t.description,
          dependsOn: t.depends_on,
          status: "waiting",
          tools: 0,
          proposed: 0,
        });
      }
    }
    const task = tasks.get(e.task_id as string);
    if (!task) continue;
    if (e.type === "task_started") Object.assign(task, { status: "running", wave: e.wave as number });
    if (e.type === "tool_call") task.tools += 1;
    if (e.type === "task_completed") {
      Object.assign(task, { status: e.status as TaskView["status"], proposed: e.proposed as number });
    }
  }
  return [...tasks.values()];
}

const STATUS_ICON = {
  waiting: <CircleDashed className="size-4 text-muted" aria-hidden />,
  running: <Loader2 className="size-4 animate-spin text-primary" aria-hidden />,
  succeeded: <CheckCircle2 className="size-4 text-success" aria-hidden />,
  failed: <XCircle className="size-4 text-danger" aria-hidden />,
  skipped: <MinusCircle className="size-4 text-muted" aria-hidden />,
};

export function AgentActivity({ events, live }: { events: WorkflowEvent[]; live: boolean }) {
  const tasks = deriveTasks(events);
  const llm = events.filter((e) => e.type === "llm_call");
  const simulated = llm.some((e) => e.simulated);
  const waves = events.filter((e) => e.type === "tasks_dispatched").map((e) => e.task_ids as string[]);
  const status = [...events].reverse().find((e) => e.type === "workflow_status")?.status as string | undefined;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bot className="size-4 text-primary" aria-hidden /> Agent activity
          {live && <Loader2 className="size-4 animate-spin text-muted" aria-label="Running" />}
        </CardTitle>
        <CardDescription>
          {events.length === 0
            ? "Send a request to watch the agents work."
            : status
              ? `Status: ${humanize(status)}`
              : "Working…"}
        </CardDescription>
      </CardHeader>
      {events.length > 0 && (
        <CardContent className="flex flex-col gap-4 text-sm">
          <div className="flex flex-wrap gap-1.5">
            <Badge tone="primary">Supervisor</Badge>
            <Badge>{llm.length} model calls</Badge>
            {simulated && <Badge title="Deterministic mock provider">Simulated</Badge>}
          </div>

          {tasks.length > 0 && (
            <ol className="flex flex-col gap-2" aria-label="Plan tasks">
              {tasks.map((t) => (
                <li key={t.id} className={cn("rounded-lg border border-border p-2.5", t.status === "running" && "border-primary/50")}>
                  <div className="flex items-center gap-2">
                    {STATUS_ICON[t.status]}
                    <span className="font-medium capitalize">{t.agent}</span>
                    <span className="ml-auto text-xs text-muted">{t.id}</span>
                  </div>
                  <p className="mt-1 text-xs text-muted">{t.description}</p>
                  <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-muted">
                    {t.dependsOn.length > 0 && <span>after {t.dependsOn.join(", ")}</span>}
                    <span className="flex items-center gap-1">
                      <Wrench className="size-3" aria-hidden /> {t.tools} tool calls
                    </span>
                    {t.status === "succeeded" && <span>{t.proposed} proposed</span>}
                  </div>
                </li>
              ))}
            </ol>
          )}

          {waves.length > 0 && (
            <div className="text-xs text-muted">
              <p className="mb-1 font-medium text-fg">Execution waves</p>
              {waves.map((w, i) => (
                <p key={i}>
                  Wave {i + 1}: {w.join(" + ")} {w.length > 1 && <span className="text-primary">(parallel)</span>}
                </p>
              ))}
            </div>
          )}
        </CardContent>
      )}
    </Card>
  );
}
