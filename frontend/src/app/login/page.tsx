"use client";

import { HeartHandshake, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Alert, Card, CardContent, Input, Label } from "@/components/ui/primitives";
import { useLogin } from "@/hooks/use-session";

const DEMO_ACCOUNTS = [
  { email: "family.nisha@careflow.example.com", label: "Family member" },
  { email: "coord.meera@careflow.example.com", label: "Coordinator" },
  { email: "admin@careflow.example.com", label: "Administrator" },
  { email: "cg.bhavna@careflow.example.com", label: "Caregiver" },
  { email: "driver.ravi@careflow.example.com", label: "Driver" },
];

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useLogin();
  const router = useRouter();

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    login.mutate({ email, password }, { onSuccess: () => router.replace("/") });
  };

  return (
    <div className="flex min-h-dvh flex-col">
      <div className="flex justify-end p-4">
        <ThemeToggle />
      </div>
      <main className="flex flex-1 items-center justify-center px-4 pb-16">
        <div className="w-full max-w-md">
          <div className="mb-8 flex flex-col items-center text-center">
            <span className="mb-4 flex size-14 items-center justify-center rounded-2xl bg-primary text-primary-fg">
              <HeartHandshake className="size-7" aria-hidden />
            </span>
            <h1 className="text-2xl font-semibold tracking-tight">Sign in to CareFlow AI</h1>
            <p className="mt-2 text-muted">Home care coordination with AI agents and human oversight.</p>
          </div>

          <Card>
            <CardContent className="p-6">
              <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="email">Email</Label>
                  <Input
                    id="email"
                    type="email"
                    autoComplete="username"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="password">Password</Label>
                  <Input
                    id="password"
                    type="password"
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                {login.error && <Alert>{login.error.message}</Alert>}
                <Button type="submit" size="lg" disabled={login.isPending || !email || !password}>
                  {login.isPending && <Loader2 className="animate-spin" aria-hidden />}
                  Sign in
                </Button>
              </form>
            </CardContent>
          </Card>

          <section aria-labelledby="demo-heading" className="mt-6 rounded-xl border border-dashed border-border p-4">
            <h2 id="demo-heading" className="text-sm font-medium">Synthetic demo accounts</h2>
            <p className="mt-1 text-xs text-muted">
              Fictional people only. The password is <code>SEED_USER_PASSWORD</code> from your <code>.env</code>.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {DEMO_ACCOUNTS.map((a) => (
                <Button key={a.email} type="button" variant="outline" size="sm" onClick={() => setEmail(a.email)}>
                  {a.label}
                </Button>
              ))}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
