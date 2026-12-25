"use client";

export function Reload() {
  return (
    <button type="button" className="s-btn" onClick={() => window.location.reload()}>
      Try again
    </button>
  );
}
