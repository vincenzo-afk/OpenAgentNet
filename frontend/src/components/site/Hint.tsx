"use client";

import { useId } from "react";

/** A question mark that explains one word. Opens on hover, focus and tap. */
export function Hint({ children }: { children: string }) {
  const id = useId();
  return (
    <span className="s-tip">
      <button type="button" aria-label="What does this mean?" aria-describedby={id}>
        ?
      </button>
      <span role="tooltip" id={id}>
        {children}
      </span>
    </span>
  );
}
