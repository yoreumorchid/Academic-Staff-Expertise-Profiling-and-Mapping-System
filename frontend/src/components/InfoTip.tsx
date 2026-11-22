import { useId, useState, type ReactNode } from "react";

/** Contextual definitions, available by pointer, keyboard and touch. */
export function InfoTip({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="relative inline-flex align-middle" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-controls={id}
        aria-describedby={open ? id : undefined}
        onClick={() => setOpen(true)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => { if (event.key === "Escape") setOpen(false); }}
        className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-current !text-[11px] !normal-case font-signature text-text-tertiary focus:outline-none focus:shadow-focus"
      >i</button>
      {open && <span id={id} role="tooltip" className="absolute left-0 top-7 z-50 w-64 max-w-[75vw] rounded-comfy border border-border-secondary bg-bg-panel p-3 text-left text-caption font-normal normal-case tracking-normal text-text-secondary shadow-floating">{children}</span>}
    </span>
  );
}
