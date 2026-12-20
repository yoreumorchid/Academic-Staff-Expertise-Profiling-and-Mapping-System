import { useEffect, useState } from "react";
import { api, extractApiError } from "../api/client";
import type { InternalExpertiseOverview } from "../types";
import { Banner, EmptyState } from "./Profile";

function shortLabel(label: string): string {
  return label.length > 34 ? `${label.slice(0, 31)}...` : label;
}

function StaffNames({ names }: { names: string[] }) {
  const [expanded, setExpanded] = useState(false);
  return <><ul className="space-y-2">{(expanded ? names : names.slice(0, 3)).map((name, index) => <li key={`${name}-${index}`} className="text-small leading-snug text-text-secondary">{name}</li>)}</ul>
    {names.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)} className="mt-2 text-caption font-semibold text-brand-green">{expanded ? "Show Less" : `Show ${names.length - 3} More`}</button>}</>;
}

function ExpertiseAreaChart({ overview }: { overview: InternalExpertiseOverview }) {
  const [hover, setHover] = useState<{ area: InternalExpertiseOverview["areas"][number]; x: number; y: number } | null>(null);
  const areas = overview.areas;
  const departments = [...new Set(areas.flatMap((area) => area.departments.map((department) => department.name)))].sort();
  const colors = ["#3b784b", "#3975a5", "#a46621", "#8653a1", "#ad4a64", "#278580", "#77703a", "#526077"];
  const colorFor = (name: string) => colors[departments.indexOf(name) % colors.length];
  const width = 900;
  const left = 250;
  const right = 150;
  const top = 28;
  const bottom = 46;
  const rowHeight = 42;
  const height = top + bottom + areas.length * rowHeight;
  const chartWidth = width - left - right;
  const maxCount = Math.max(...areas.map((area) => area.staff_count), 1);
  const tickStep = Math.max(1, Math.ceil(maxCount / 5));
  const axisMax = Math.ceil(maxCount / tickStep) * tickStep;
  const ticks = Array.from(
    { length: axisMax / tickStep + 1 },
    (_, index) => index * tickStep,
  );
  const xFor = (value: number) => left + (value / axisMax) * chartWidth;

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full rounded-comfy bg-bg-deepest"
        role="img"
        aria-label="Horizontal bar chart showing staff coverage by expertise area"
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((tick) => {
          const x = xFor(tick);
          return (
            <g key={tick}>
              <line x1={x} y1={top - 8} x2={x} y2={height - bottom} stroke="#e1e4ea" />
              <text x={x} y={height - 25} textAnchor="middle" fontSize="12" fill="#6b7079">
                {tick}
              </text>
            </g>
          );
        })}
        <text x={width - 12} y={height - 6} fontWeight="700" textAnchor="end" fontSize="12" fill="#6b7079">
          Number Of Staff Profiles
        </text>
        {areas.map((area, index) => {
          const y = top + index * rowHeight;
          const barWidth = (area.staff_count / axisMax) * chartWidth;
          const detail = `${area.label}: ${area.staff_count} staff`;
          let offset = 0;
          return (
            <g
              key={area.label}
              aria-label={detail}
              onMouseLeave={() => setHover(null)}
              onMouseMove={(event) => setHover({ area, x: Math.min(event.clientX + 16, window.innerWidth - 304), y: Math.max(8, Math.min(event.clientY + 12, window.innerHeight - (80 + area.departments.length * 36))) })}
            >
              
              <text x={left - 14} y={y + 21} textAnchor="end" fontSize="13" fill="#3d4148">
                {shortLabel(area.label)}
              </text>
              {[...area.departments].sort((a, b) => a.name.localeCompare(b.name)).map((department) => {
                const x = xFor(offset);
                offset += department.staff_count;
                return <rect key={department.name} x={x} y={y + 7} width={(department.staff_count / axisMax) * chartWidth} height={22} fill={colorFor(department.name)} />;
              })}
              <text x={Math.min(left + barWidth + 10, width - right + 8)} y={y + 22} fontSize="12" fontWeight="600" fill="#3d4148">
                {area.staff_count} staff
              </text>
            </g>
          );
        })}
      </svg>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-caption text-text-secondary" aria-label="Departments">
        {departments.map((name) => <li key={name} className="flex items-center gap-2"><span aria-hidden="true" className="h-3 w-3 rounded-sm" style={{ backgroundColor: colorFor(name) }} />{name}</li>)}
      </ul>
      {hover && <div role="tooltip" className="pointer-events-none fixed z-50 w-72 rounded-comfy border border-border-secondary bg-white p-3 text-small shadow-floating" style={{ left: hover.x, top: hover.y }}><div className="mb-2 font-semibold">{hover.area.label}</div><dl className="space-y-2">{hover.area.departments.map(department => <div key={department.name} className="flex justify-between gap-4"><dt className="!normal-case">{department.name}</dt><dd className="shrink-0 font-semibold">{department.staff_count}</dd></div>)}</dl></div>}

    </div>
  );
}

function ExpertiseStaffTable({ overview }: { overview: InternalExpertiseOverview }) {
  const areas = overview.areas;
  const departments = [...new Set(areas.flatMap(area => area.departments.map(department => department.name)))].sort();
  return (      <section className="card text-small text-text-secondary">
        <h4 className="text-heading-3 font-announce">Staff Expertise Overview</h4>
        <div className="mt-5 overflow-x-auto">
          <table className="min-w-full text-left [&_th]:p-4 [&_td]:p-4 [&_tbody_tr]:border-b [&_tbody_tr]:border-border-secondary">
            <thead><tr><th scope="col" className="sticky left-0 z-10 min-w-52 border-r border-border-primary">Expertise Area</th>{departments.map((name) => <th scope="col" className="min-w-52" key={name}>{name}</th>)}</tr></thead>
            <tbody>{areas.map((area) => <tr key={area.label} className="align-top"><th scope="row" className="sticky left-0 border-r border-border-secondary bg-slate-50 font-semibold text-slate-800">{area.label}</th>{departments.map((name) => <td className="min-w-52" key={name}>{area.departments.find(department => department.name === name) ? <StaffNames names={area.departments.find(department => department.name === name)!.staff_names} /> : <span className="text-text-quaternary" aria-label="No staff">—</span>}</td>)}</tr>)}</tbody>
          </table>
        </div>
      </section>);
}

export function InternalExpertisePanel(_props: { embedded?: boolean }) {
  const [overview, setOverview] = useState<InternalExpertiseOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api.get<InternalExpertiseOverview>("/expertise/internal")
      .then(({ data }) => {
        if (active) setOverview(data);
      })
      .catch((err) => {
        if (active) setError(extractApiError(err, "Could not load the expertise overview."));
      });
    return () => { active = false; };
  }, []);

  if (error) return <Banner kind="error">{error}</Banner>;
  if (!overview) {
    return <div className="card text-small text-text-tertiary">Loading expertise overview…</div>;
  }

  return (
    <section className="space-y-6">
      <dl className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="card flex items-center justify-between gap-4">
          <dt className="flex items-center gap-2 text-small font-semibold text-text-secondary">
            Total Staff

          </dt>
          <dd className="text-heading-2 font-semibold tabular-nums">{overview.total_academic_staff.toLocaleString()}</dd>
        </div>
        <div className="card flex items-center justify-between gap-4">
          <dt className="flex items-center gap-2 text-small font-semibold text-text-secondary">
            Total Expertise Areas

          </dt>
          <dd className="text-heading-2 font-semibold tabular-nums">{overview.total_expertise_areas.toLocaleString()}</dd>
        </div>
      </dl>

      {overview.areas.length === 0 ? (
        <div className="card">
          <EmptyState text="No expertise data yet." />
        </div>
      ) : (
        <>
          <div className="card space-y-3">
            <div className="flex items-center gap-2">
              <h3 className="text-heading-3 font-announce text-text-primary">Top Expertise Areas</h3>

            </div>
            <ExpertiseAreaChart overview={overview} />
          </div>
          <ExpertiseStaffTable overview={overview} />


        </>
      )}

    </section>
  );
}

