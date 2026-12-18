import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "Workflow history" };

export default function Page() {
  return (
    <ComingSoon
      title="Workflow history"
      phase={3}
      description="Every workflow, its tasks and their real outcomes."
      features={[
        "Search and filters",
        "Per-task results and failures",
        "Traces",
        "Resume eligible interrupted workflows",
      ]}
    />
  );
}