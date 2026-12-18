import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "AI assistant" };

export default function Page() {
  return (
    <ComingSoon
      title="AI assistant"
      phase={2}
      description="Chat with the supervisor agent to request changes in plain language, in English, Gujarati or Hindi."
      features={[
        "Streaming responses and persistent threads",
        "Live agent activity indicators",
        "Structured result cards and approval cards",
        "Model selection (mock provider by default)",
      ]}
    />
  );
}