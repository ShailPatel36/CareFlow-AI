"use client";

import { Check, Loader2 } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  Alert,
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Select,
} from "@/components/ui/primitives";
import { useSession, useUpdateProfile } from "@/hooks/use-session";
import { LANGUAGE_LABELS, ROLE_LABELS, type Language, type User } from "@/lib/types";

function ProfileForm({ user }: { user: User }) {
  const [name, setName] = useState(user.full_name);
  const [lang, setLang] = useState<Language>(user.preferred_language);
  const update = useUpdateProfile();
  const dirty = name.trim() !== user.full_name || lang !== user.preferred_language;

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        update.mutate({ full_name: name.trim(), preferred_language: lang });
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="full_name">Full name</Label>
          <Input id="full_name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="language">Preferred language</Label>
          <Select id="language" value={lang} onChange={(e) => setLang(e.target.value as Language)}>
            {(Object.keys(LANGUAGE_LABELS) as Language[]).map((l) => (
              <option key={l} value={l}>
                {LANGUAGE_LABELS[l]}
              </option>
            ))}
          </Select>
          <p className="text-xs text-muted">
            The assistant will reply in this language (Phase 2). Translated menus arrive in Phase 5.
          </p>
        </div>
      </div>
      <div className="grid gap-1 text-sm sm:grid-cols-2">
        <p>
          <span className="text-muted">Email:</span> {user.email}
        </p>
        <p>
          <span className="text-muted">Role:</span> {ROLE_LABELS[user.role]}
        </p>
      </div>
      {update.error && <Alert>{update.error.message}</Alert>}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={!dirty || !name.trim() || update.isPending}>
          {update.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save profile
        </Button>
        {update.isSuccess && !dirty && (
          <span role="status" className="flex items-center gap-1 text-sm text-success">
            <Check className="size-4" aria-hidden /> Saved
          </span>
        )}
      </div>
    </form>
  );
}

export default function SettingsPage() {
  const { data: user } = useSession();
  if (!user) return null;

  return (
    <>
      <PageHeader title="Settings" description="Your profile and display preferences." />
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
          </CardHeader>
          <CardContent>
            <ProfileForm key={user.id} user={user} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Appearance</CardTitle>
            <CardDescription>Light, dark, or follow your device.</CardDescription>
          </CardHeader>
          <CardContent>
            <ThemeToggle />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              Agents, prompts and business rules <Badge>Phase 5</Badge>
            </CardTitle>
            <CardDescription>
              Model provider per agent, versioned system prompts and configurable rule values (stored in the database
              today, editable here once the agent system exists).
            </CardDescription>
          </CardHeader>
        </Card>
      </div>
    </>
  );
}
