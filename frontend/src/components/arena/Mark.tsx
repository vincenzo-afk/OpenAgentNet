/** Six shapes, so that nothing depends on colour. With x and y it is placed inside another drawing. */
export function Mark({ i, x, y, size = 16 }: { i: number; x?: number; y?: number; size?: number }) {
  const s = [
    <circle key="0" cx="8" cy="8" r="5.5" fill="currentColor" />,
    <rect key="1" x="3" y="3" width="10" height="10" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
    <path key="2" d="M8 2.2 14 13H2z" fill="currentColor" />,
    <path key="3" d="m8 1.5 6.5 6.5L8 14.5 1.5 8z" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
    <path key="4" d="M3 3l10 10M13 3 3 13" stroke="currentColor" strokeWidth="3" />,
    <circle key="5" cx="8" cy="8" r="5" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
  ];
  const at = x === undefined || y === undefined ? {} : { x: x - size / 2, y: y - size / 2 };
  return (
    <svg viewBox="0 0 16 16" width={size} height={size} aria-hidden {...at}>
      {s[i % s.length]}
    </svg>
  );
}

/** After six shapes the lines change too, so that no two of the first eighteen look alike. */
export const dash = (i: number) => ["", "7 4", "2 3"][Math.floor(i / 6) % 3] || undefined;
