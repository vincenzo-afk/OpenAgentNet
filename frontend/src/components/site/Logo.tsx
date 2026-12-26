import { useId } from "react";

/** One arm of the mark, drawn for the node at the top. The other two are the same, turned by a third. */
const ARM = {
  outer: "M-30,-177 C-112,-160 -176,-92 -174,12 C-163,-82 -106,-144 -32,-159 Z",
  inner: "M-26,-142 C-72,-130 -106,-100 -125,-56 C-100,-96 -66,-121 -20,-133 Z",
  broad: "M24,-168 C88,-146 128,-62 82,36 C86,-46 54,-110 4,-138 Z",
  light: "M22,-156 C78,-126 104,-50 83,34 C93,-50 66,-114 18,-147 Z",
  cap: "M-46,-196 C-30,-232 14,-234 38,-206 C12,-224 -22,-222 -46,-196 Z",
};
const THIRDS = [0, 120, 240];

/**
 * The mark: three agents that shine, joined by the arcs between them. It turns slowly in the header and
 * faster, with the agents lighting up one after another, while something loads (`busy`).
 * It stands still for visitors who asked for less motion.
 */
export function Logo({ busy = false }: { busy?: boolean }) {
  const id = useId().replace(/[^\w-]/g, "");
  return (
    <svg className={busy ? "s-mark is-busy" : "s-mark"} viewBox="-240 -240 480 480" aria-hidden>
      <defs>
        <linearGradient id={`${id}a`} x1="1" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" />
          <stop offset="1" stopColor="#8a8a8a" />
        </linearGradient>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0" stopColor="#8f8f8f" />
          <stop offset="1" stopColor="#4a4a4a" />
        </linearGradient>
        <radialGradient id={`${id}g`}>
          <stop offset="0.3" stopColor="#fff" stopOpacity="0.7" />
          <stop offset="0.6" stopColor="#fff" stopOpacity="0.2" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </radialGradient>
      </defs>
      {THIRDS.map((turn) => (
        <g key={turn} transform={`rotate(${turn})`}>
          <path d={ARM.outer} fill={`url(#${id}a)`} />
          <path d={ARM.inner} fill={`url(#${id}a)`} opacity="0.75" />
          <path d={ARM.broad} fill={`url(#${id}b)`} />
          <path d={ARM.light} fill="#e8e8e8" />
          <path d={ARM.cap} fill="#e0e0e0" />
        </g>
      ))}
      {THIRDS.map((turn) => (
        <g key={turn} transform={`rotate(${turn}) translate(0 -168)`}>
          <g className="s-mark-node">
            <circle className="s-mark-glow" r="88" fill={`url(#${id}g)`} />
            <circle r="35" fill="#a3a3a3" />
            <circle r="22" fill="#fff" />
          </g>
        </g>
      ))}
    </svg>
  );
}
