// Mirrors backend Pydantic schemas (app/schemas). Keep in sync; Phase 6 generates these from OpenAPI.

export type Role = "admin" | "family" | "coordinator" | "caregiver" | "transport_staff";
export type Language = "en" | "gu" | "hi";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  preferred_language: Language;
  last_login_at: string | null;
}

export interface LoginResponse {
  user: User;
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface ResidentSummary {
  id: string;
  first_name: string;
  last_name: string;
  preferred_language: Language;
  service_area: string;
  uses_wheelchair: boolean;
  is_active: boolean;
}

export interface ResidentDetail extends ResidentSummary {
  date_of_birth: string;
  mobility_notes: string | null;
  meal_preferences: {
    diet_tags: string[];
    allergy_restrictions: string[];
    notes: string | null;
    documented_at: string;
  } | null;
  family_contacts: {
    user_id: string;
    full_name: string;
    relationship_label: string;
    is_primary_contact: boolean;
  }[];
}

export interface ResidentSchedule {
  resident_id: string;
  from_date: string;
  to_date: string;
  attendance: { id: string; service_date: string; status: string; reason: string | null }[];
  transport: {
    id: string;
    service_date: string;
    direction: string;
    status: string;
    departs_at: string;
    vehicle_name: string;
    pickup_address_label: string;
  }[];
  meals: {
    id: string;
    service_date: string;
    meal_type: string;
    status: string;
    meal_name: string;
    diet_tags: string[];
  }[];
  activities: {
    id: string;
    activity_id: string;
    title: string;
    category: string;
    starts_at: string;
    status: string;
  }[];
  caregiver_visits: {
    id: string;
    caregiver_name: string;
    starts_at: string;
    ends_at: string;
    service_type: string;
    status: string;
  }[];
}

export interface Conversation {
  id: string;
  title: string;
  language: Language;
  created_at: string;
  updated_at: string;
}

export interface PlanAction {
  action_id: string;
  task_id: string;
  agent: string;
  kind: "attendance.mark_absent" | "transport.cancel_booking" | "meal.cancel_reservation";
  service_date: string;
  label: string;
  details: Record<string, string>;
}

export type MessagePayload =
  | {
      type: "plan";
      workflow_id: string;
      plan_version: number;
      plan_hash: string;
      resident_name: string;
      service_date: string;
      actions: PlanAction[];
      incomplete_agents: string[];
      simulated: boolean;
    }
  | { type: "clarification"; question: string }
  | { type: "handoff"; category: "emergency" | "clinical" | "other"; emergency: boolean };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  content_type: "text" | "card";
  payload: MessagePayload | null;
  workflow_id: string | null;
  created_at: string;
}

export interface PostMessageResult {
  message: ChatMessage;
  workflow_id: string;
  resumed: boolean;
}

export type WorkflowStatus =
  | "planning"
  | "awaiting_clarification"
  | "awaiting_approval"
  | "executing"
  | "completed"
  | "partially_completed"
  | "failed"
  | "rejected"
  | "escalated"
  | "needs_review";

/** One Server-Sent Event from /workflows/{id}/events (payload fields vary by type). */
export interface WorkflowEvent {
  id: number;
  type: string;
  created_at: string;
  [key: string]: unknown;
}

export const LANGUAGE_LABELS: Record<Language, string> = {
  en: "English",
  gu: "ગુજરાતી (Gujarati)",
  hi: "हिन्दी (Hindi)",
};

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Administrator",
  family: "Family member",
  coordinator: "Care coordinator",
  caregiver: "Caregiver",
  transport_staff: "Transportation staff",
};
