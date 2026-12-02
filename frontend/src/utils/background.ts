import type { AcademicBackgroundInput } from "../types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** CV periods omit unknown dates; a single award date is an event, not tenure. */
export function formatBackgroundPeriod(
  record: Pick<AcademicBackgroundInput, "category" | "start_date" | "end_date">,
): string {
  function display(value: string | null | undefined): string {
    if (!value) return "";
    const date = new Date(value);
    const monthYear = `${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
    return record.category === "award" ? `${date.getUTCDate()} ${monthYear}` : monthYear;
  }
  const start = display(record.start_date);
  const end = display(record.end_date);
  if (start && end) return `${start} – ${end}`;
  if (record.category === "award") return start || end;
  if (start) return `${start} – Present`;
  return end ? `Until ${end}` : "";
}
