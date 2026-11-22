import type { PortfolioType, UserRole } from "../types";

export const ROLE_LABELS: Record<UserRole, string> = {
  academic_staff: "Academic Staff",
  faculty_administrator: "Faculty Administrator",
};

export const PORTFOLIO_LABELS: Record<PortfolioType, string> = {
  faculty_manager: "Faculty Manager",
  head_of_department: "Head of Department",
  deputy_dean_research: "Deputy Dean (Research)",
  deputy_dean_ugpg: "Deputy Dean (UG/PG)",
};
