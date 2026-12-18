"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { get, patch, post } from "@/lib/api";
import type { Language, LoginResponse, User } from "@/lib/types";

export const SESSION_KEY = ["session"] as const;

export function useSession() {
  return useQuery({ queryKey: SESSION_KEY, queryFn: () => get<User>("/auth/me") });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (creds: { email: string; password: string }) => post<LoginResponse>("/auth/login", creds),
    onSuccess: (data) => {
      qc.clear();
      qc.setQueryData(SESSION_KEY, data.user);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => post<void>("/auth/logout"),
    // Drop every cached query so no data from this user survives into the next session.
    onSettled: () => qc.clear(),
  });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (changes: { full_name?: string; preferred_language?: Language }) =>
      patch<User>("/auth/me", changes),
    onSuccess: (user) => qc.setQueryData(SESSION_KEY, user),
  });
}
