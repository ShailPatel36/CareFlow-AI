import { Construction } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/primitives";

/** Honest placeholder: says exactly what will be here and when, instead of fake controls. */
export function ComingSoon({
  title,
  phase,
  description,
  features,
}: {
  title: string;
  phase: number;
  description: string;
  features: string[];
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card>
        <CardContent className="flex flex-col gap-4 p-8 sm:flex-row">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary">
            <Construction className="size-6" aria-hidden />
          </span>
          <div>
            <p className="font-semibold">Planned for Phase {phase}</p>
            <p className="mt-1 text-sm text-muted">
              This page is not built yet. Nothing here is simulated: it will appear once the backend capability
              behind it exists and is tested.
            </p>
            <ul className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
              {features.map((f) => (
                <li key={f} className="flex gap-2">
                  <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-primary" />
                  {f}
                </li>
              ))}
            </ul>
          </div>
        </CardContent>
      </Card>
    </>
  );
}
