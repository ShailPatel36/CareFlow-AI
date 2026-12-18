import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "Monitoring and analytics" };

export default function Page() {
  return (
    <ComingSoon
      title="Monitoring and analytics"
      phase={6}
      description="Measured telemetry from real workflow runs."
      features={[
        "Token usage and estimated cost (unknown shown as unknown, not zero)",
        "Agent execution times",
        "Success rates and tool failures",
        "Model usage",
      ]}
    />
  );
}