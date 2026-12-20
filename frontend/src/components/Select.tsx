import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

type Option<T extends string> = { value: T; label: string };

/** Shared single-select with a styled popup and keyboard navigation. */
export function Select<T extends string>({ id, label, value, options, onChange, className = "" }: {
  id?: string;
  label: string;
  value: T;
  options: readonly Option<T>[];
  onChange: (value: T) => void;
  className?: string;
}) {
  const generatedId = useId();
  const controlId = id ?? generatedId;
  const listId = `${controlId}-options`;
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const search = useRef({ text: "", time: 0 });
  const selected = Math.max(0, options.findIndex(option => option.value === value));
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(selected);

  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);

  useEffect(() => {
    if (open) document.getElementById(`${listId}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, listId]);

  function choose(index: number) {
    onChange(options[index].value);
    setOpen(false);
    button.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "Escape" || event.key === "Tab") {
      setOpen(false);
      if (event.key === "Escape") event.preventDefault();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setActive(open ? Math.max(0, Math.min(options.length - 1, active + (event.key === "ArrowDown" ? 1 : -1))) : selected);
      setOpen(true);
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      setActive(event.key === "Home" ? 0 : options.length - 1);
      setOpen(true);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (open) choose(active);
      else { setActive(selected); setOpen(true); }
    } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      const now = Date.now();
      search.current = { text: (now - search.current.time < 700 ? search.current.text : "") + event.key.toLowerCase(), time: now };
      const index = options.findIndex(option => option.label.toLowerCase().startsWith(search.current.text));
      if (index >= 0) { setActive(index); setOpen(true); }
    }
  }

  return (
    <div ref={root} className={`relative ${className}`}>
      <button ref={button} id={controlId} type="button" role="combobox" aria-label={label}
        aria-haspopup="listbox" aria-expanded={open} aria-controls={listId}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        className="input flex items-center justify-between gap-4 !text-left !font-normal !normal-case"
        onBlur={event => { if (!root.current?.contains(event.relatedTarget as Node | null)) setOpen(false); }}
        onClick={() => { setActive(selected); setOpen(!open); }} onKeyDown={onKeyDown}>
        <span>{options[selected]?.label}</span>
        <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="h-4 w-4 shrink-0 text-text-tertiary"><path d="m4 6 4 4 4-4" /></svg>
      </button>
      {open && <ul id={listId} role="listbox" aria-label={label}
        className="absolute left-0 top-full z-40 mt-2 max-h-64 w-full min-w-max overflow-y-auto rounded-comfy border border-border-primary bg-white p-1 shadow-floating">
        {options.map((option, index) => <li key={option.value} id={`${listId}-${index}`} role="option" aria-selected={option.value === value}
          className={`flex cursor-pointer items-center justify-between gap-5 rounded px-3 py-2.5 text-small ${active === index ? "bg-bg-secondary text-text-primary" : "text-text-secondary"} ${option.value === value ? "font-semibold text-brand-green" : "font-normal"}`}
          onPointerMove={() => setActive(index)} onMouseDown={event => event.preventDefault()} onClick={() => choose(index)}>
          {option.label}<span aria-hidden="true" className="w-4">{option.value === value ? "✓" : ""}</span>
        </li>)}
      </ul>}
    </div>
  );
}
