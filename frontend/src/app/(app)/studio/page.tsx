import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "Orchestration studio" };

export default function Page() {
  return (
    <ComingSoon
      title="Orchestration studio"
      phase={5}
      description="Watch a workflow move through the agent graph in real time."
      features={[
        "Interactive React Flow graph of agents and tasks",
        "Task dependencies and parallel branches",
        "Execution timeline",
        "Inspect each node's inputs and outputs",
      ]}
    />
  );
}