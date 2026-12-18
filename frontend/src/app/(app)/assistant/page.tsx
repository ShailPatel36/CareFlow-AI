"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, MessageSquarePlus, Send } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { AgentActivity } from "@/components/assistant/agent-activity";
import { MessageBubble } from "@/components/assistant/message-cards";
import { Button } from "@/components/ui/button";
import { Alert, Card, Skeleton } from "@/components/ui/primitives";
import { useWorkflowStream } from "@/hooks/use-workflow-stream";
import { get, post } from "@/lib/api";
import type { ChatMessage, Conversation, PostMessageResult } from "@/lib/types";
import { cn } from "@/lib/utils";

const SUGGESTIONS = [
  "My father will not attend day care tomorrow. Please cancel his transportation and lunch.",
  "Please cancel Mom's lunch on Friday.",
  "મારા પપ્પા આવતીકાલે ડે કેરમાં નહીં આવે",
  "Book the temple outing for my father on Saturday",
];

export default function AssistantPage() {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [streamingId, setStreamingId] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: () => get<Conversation[]>("/conversations"),
  });
  const activeId = selected ?? conversations.data?.[0]?.id ?? null;

  const messages = useQuery({
    queryKey: ["messages", activeId],
    queryFn: () => get<ChatMessage[]>(`/conversations/${activeId}/messages`),
    enabled: activeId !== null,
  });

  // Show the activity of the workflow being streamed, else the conversation's latest workflow.
  const latestWorkflow = useMemo(
    () => [...(messages.data ?? [])].reverse().find((m) => m.workflow_id)?.workflow_id ?? null,
    [messages.data],
  );
  const workflowId = streamingId ?? latestWorkflow;
  const stream = useWorkflowStream(workflowId, () => {
    qc.invalidateQueries({ queryKey: ["messages", activeId] });
    qc.invalidateQueries({ queryKey: ["conversations"] });
  });
  const assistantMessages = stream.events.filter((e) => e.type === "assistant_message").length;
  const busy = stream.live && streamingId !== null;

  useEffect(() => {
    if (assistantMessages > 0) qc.invalidateQueries({ queryKey: ["messages", activeId] });
  }, [assistantMessages, activeId, qc]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.data?.length, busy]);

  const create = useMutation({
    mutationFn: () => post<Conversation>("/conversations", {}),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["conversations"] });
      setSelected(c.id);
      setStreamingId(null);
    },
  });

  const send = useMutation({
    mutationFn: async (content: string) => {
      const convId = activeId ?? (await post<Conversation>("/conversations", {})).id;
      const result = await post<PostMessageResult>(`/conversations/${convId}/messages`, { content });
      return { convId, result };
    },
    onSuccess: ({ convId, result }) => {
      setSelected(convId);
      setDraft("");
      setStreamingId(result.workflow_id);
      qc.invalidateQueries({ queryKey: ["messages", convId] });
      qc.invalidateQueries({ queryKey: ["conversations"] });
    },
  });

  const submit = (text = draft) => {
    const content = text.trim();
    if (content && !busy && !send.isPending) send.mutate(content);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[240px_1fr] xl:grid-cols-[240px_1fr_300px]">
      {/* Conversations */}
      <aside aria-label="Conversations" className="flex flex-col gap-3">
        <Button variant="outline" onClick={() => create.mutate()} disabled={create.isPending}>
          <MessageSquarePlus aria-hidden /> New conversation
        </Button>
        <nav className="flex max-h-[60dvh] flex-col gap-1 overflow-y-auto">
          {conversations.isPending && <Skeleton className="h-9" />}
          {conversations.data?.map((c) => (
            <button
              key={c.id}
              onClick={() => {
                setSelected(c.id);
                setStreamingId(null);
              }}
              aria-current={c.id === activeId ? "true" : undefined}
              className={cn(
                "truncate rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-surface-2 hover:text-fg",
                c.id === activeId && "bg-primary-soft text-primary hover:bg-primary-soft hover:text-primary",
              )}
            >
              {c.title}
            </button>
          ))}
        </nav>
      </aside>

      {/* Thread */}
      <Card className="flex min-h-[70dvh] flex-col">
        <div className="flex-1 overflow-y-auto p-4 sm:p-6" aria-live="polite">
          {messages.data && messages.data.length > 0 ? (
            <ul className="flex flex-col gap-4">
              {messages.data.map((m) => (
                <MessageBubble key={m.id} message={m} />
              ))}
              {busy && (
                <li className="flex items-center gap-2 text-sm text-muted">
                  <Loader2 className="size-4 animate-spin" aria-hidden /> Agents are checking the schedule…
                </li>
              )}
            </ul>
          ) : (
            <div className="mx-auto flex max-w-lg flex-col items-center py-10 text-center">
              <h1 className="text-xl font-semibold">How can I help today?</h1>
              <p className="mt-2 text-muted">
                Tell me about an absence, a ride or a meal, in English, Gujarati or Hindi. I&apos;ll check the
                schedule and show you exactly what would change before anything happens.
              </p>
              <div className="mt-6 flex w-full flex-col gap-2">
                {SUGGESTIONS.map((s) => (
                  <Button key={s} variant="outline" className="h-auto justify-start whitespace-normal py-2.5 text-left" onClick={() => submit(s)}>
                    {s}
                  </Button>
                ))}
              </div>
            </div>
          )}
          <div ref={bottom} />
        </div>

        <form
          className="border-t border-border p-3 sm:p-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          {send.error && <Alert className="mb-3">{send.error.message}</Alert>}
          <div className="flex items-end gap-2">
            <label htmlFor="composer" className="sr-only">
              Message
            </label>
            <textarea
              id="composer"
              rows={2}
              maxLength={2000}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={busy ? "Please wait while the agents finish…" : "Type your request…"}
              disabled={busy}
              className="min-h-12 flex-1 resize-none rounded-lg border border-border bg-surface px-3 py-2.5 text-base"
            />
            <Button type="submit" size="lg" disabled={busy || send.isPending || !draft.trim()} aria-label="Send">
              {send.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
            </Button>
          </div>
          <p className="mt-2 text-xs text-muted">
            Synthetic demo data. Not for medical questions or emergencies: in an emergency call 911.
          </p>
        </form>
      </Card>

      {/* Live agent activity */}
      <div className="hidden xl:block">
        <AgentActivity events={stream.events} live={stream.live} />
      </div>
    </div>
  );
}
