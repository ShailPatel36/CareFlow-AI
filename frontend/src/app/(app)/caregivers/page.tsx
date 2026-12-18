import { ComingSoon } from "@/components/coming-soon";

export const metadata = { title: "Caregivers" };

export default function Page() {
  return (
    <ComingSoon
      title="Caregivers"
      phase={4}
      description="Caregiver profiles, availability and assignments."
      features={[
        "Skills and language filters",
        "Availability calendar",
        "Current assignments",
        "Scheduling conflict detection",
      ]}
    />
  );
}