import {
  Activity,
  BarChart3,
  Bot,
  CheckSquare,
  History,
  LayoutDashboard,
  Settings,
  UserRound,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Phase in which the page becomes functional; undefined = working now. */
  phase?: number;
}

export const NAV: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/assistant", label: "AI assistant", icon: Bot, phase: 2 },
  { href: "/studio", label: "Orchestration studio", icon: Activity, phase: 5 },
  { href: "/approvals", label: "Approval center", icon: CheckSquare, phase: 3 },
  { href: "/residents", label: "Residents", icon: Users },
  { href: "/caregivers", label: "Caregivers", icon: UserRound, phase: 4 },
  { href: "/workflows", label: "Workflow history", icon: History, phase: 3 },
  { href: "/monitoring", label: "Monitoring", icon: BarChart3, phase: 6 },
  { href: "/settings", label: "Settings", icon: Settings },
];
