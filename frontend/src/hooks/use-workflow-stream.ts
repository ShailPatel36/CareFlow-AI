"use client";

import { useEffect, useReducer } from "react";

import { API_BASE_URL } from "@/lib/api";
import type { WorkflowEvent } from "@/lib/types";

const EVENT_TYPES = [
  "workflow_started",
  "llm_call",
  "plan_created",
  "tasks_dispatched",
  "task_started",
  "tool_call",
  "task_completed",
  "workflow_status",
  "assistant_message",
  "clarification_received",
  "approval_requested",
  "stream_end",
];

type State = { workflowId: string | null; events: WorkflowEvent[]; live: boolean; error: boolean };
type Action =
  | { type: "reset"; workflowId: string | null }
  | { type: "event"; event: WorkflowEvent }
  | { type: "closed"; error?: boolean };

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "reset":
      return { workflowId: action.workflowId, events: [], live: action.workflowId !== null, error: false };
    case "event":
      // Reconnects replay from Last-Event-ID; ignore anything already seen.
      if (state.events.some((e) => e.id === action.event.id)) return state;
      return { ...state, events: [...state.events, action.event] };
    case "closed":
      return { ...state, live: false, error: action.error ?? false };
  }
}

/**
 * Subscribes to a workflow's Server-Sent Events. The server closes the stream when a run
 * segment ends (`stream_end`); we close the EventSource then, or the browser would reconnect.
 */
export function useWorkflowStream(workflowId: string | null, onEnd?: () => void) {
  const [state, dispatch] = useReducer(reducer, { workflowId: null, events: [], live: false, error: false });

  useEffect(() => {
    dispatch({ type: "reset", workflowId });
    if (!workflowId) return;
    const source = new EventSource(`${API_BASE_URL}/api/v1/workflows/${workflowId}/events`, {
      withCredentials: true,
    });
    const handle = (msg: MessageEvent<string>) => {
      const data = JSON.parse(msg.data) as Omit<WorkflowEvent, "id">;
      dispatch({ type: "event", event: { ...data, id: Number(msg.lastEventId) } as WorkflowEvent });
      if (data.type === "stream_end") {
        source.close();
        dispatch({ type: "closed" });
        onEnd?.();
      }
    };
    EVENT_TYPES.forEach((t) => source.addEventListener(t, handle as EventListener));
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) dispatch({ type: "closed", error: true });
    };
    return () => source.close();
    // onEnd is intentionally excluded: callers pass inline callbacks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workflowId]);

  return state;
}
