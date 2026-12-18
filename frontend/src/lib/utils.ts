import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Schedules are shown in the agency's timezone (as the backend computes them), not the viewer's. */
export const AGENCY_TZ = process.env.NEXT_PUBLIC_AGENCY_TIMEZONE ?? "America/New_York";

export function formatDate(iso: string, opts: Intl.DateTimeFormatOptions = { dateStyle: "medium" }) {
  // Plain dates (YYYY-MM-DD) are calendar days: format them at noon UTC so no timezone shifts the day.
  const isPlainDate = iso.length === 10;
  const d = new Date(isPlainDate ? `${iso}T12:00:00Z` : iso);
  return new Intl.DateTimeFormat(undefined, { ...opts, timeZone: isPlainDate ? "UTC" : AGENCY_TZ }).format(d);
}

export function formatTime(iso: string) {
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone: AGENCY_TZ }).format(
    new Date(iso),
  );
}

/** YYYY-MM-DD of an instant, in the agency timezone. */
export function agencyDay(iso: string) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: AGENCY_TZ }).format(new Date(iso));
}

export function humanize(value: string) {
  return value.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
