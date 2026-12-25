"use client";

import { ReactNode, useState } from "react";

/** The filter column. On small screens it folds behind one button so results come first. */
export function FilterDrawer({ active, clear, children }: { active: number; clear: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="s-filterbox">
      <button type="button" className="s-filter-toggle" aria-expanded={open} aria-controls="filters" onClick={() => setOpen(!open)}>
        {open ? "Hide choices" : "Narrow it down"}
        {active > 0 && ` (${active})`}
      </button>
      <aside id="filters" className={open ? "s-facets is-open" : "s-facets"} aria-label="Filters">
        {active > 0 && clear}
        {children}
      </aside>
    </div>
  );
}
