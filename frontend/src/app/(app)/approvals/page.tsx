import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "Approval center" };

export default function Page() {
  return (
    <ComingSoon
      title="Approval center"
      phase={3}
      description="Review every proposed change before anything is executed."
      features={[
        "Pending requests with exact plan previews",
        "Approve, reject, modify or escalate",
        "Approval bound to the plan version you saw",
        "Approval and rejection history",
      ]}
    />
  );
}