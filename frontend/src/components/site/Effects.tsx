"use client";

import { ReactNode, useEffect, useRef, useState } from "react";

const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/* One IntersectionObserver shared by every Reveal (a hub page has dozens). */
type RevealCallback = () => void;
let sharedObserver: IntersectionObserver | null = null;
const revealCallbacks = new WeakMap<Element, RevealCallback>();

function observeOnce(el: Element, cb: RevealCallback): () => void {
  if (typeof IntersectionObserver === "undefined") {
    cb();
    return () => {};
  }
  sharedObserver ??= new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        revealCallbacks.get(entry.target)?.();
        revealCallbacks.delete(entry.target);
        sharedObserver?.unobserve(entry.target);
      }
    },
    { threshold: 0.15 },
  );
  revealCallbacks.set(el, cb);
  sharedObserver.observe(el);
  return () => {
    revealCallbacks.delete(el);
    sharedObserver?.unobserve(el);
  };
}

/** Fades/slides children in when they scroll into view. */
export function Reveal({
  children,
  delay = 0,
  className = "",
  as: Tag = "div",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
  as?: "div" | "section" | "li" | "article";
}) {
  const ref = useRef<HTMLElement | null>(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    return observeOnce(el, () => setShown(true));
  }, []);
  return (
    <Tag
      ref={ref as never}
      className={`s-reveal ${shown ? "is-in" : ""} ${className}`}
      style={{ transitionDelay: `${delay}ms` }}
    >
      {children}
    </Tag>
  );
}

const GLYPHS = "!<>-_\\/[]{}=+*^?#01";

/** Decodes text from random glyphs, once, when mounted. */
export function Scramble({ text, className = "" }: { text: string; className?: string }) {
  const [out, setOut] = useState(text);
  useEffect(() => {
    if (reducedMotion()) return;
    let frame = 0;
    let raf = 0;
    const total = text.length * 2 + 18;
    const tick = () => {
      frame++;
      setOut(
        text
          .split("")
          .map((ch, i) => {
            if (ch === " " || frame > i * 2 + 18) return ch;
            return GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
          })
          .join(""),
      );
      if (frame < total) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [text]);
  return (
    <span className={className} aria-label={text}>
      <span aria-hidden>{out}</span>
    </span>
  );
}

/** Counts up to a number when visible. */
export function CountUp({ to, suffix = "" }: { to: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      io.disconnect();
      if (reducedMotion()) return setN(to);
      const start = performance.now();
      const step = (t: number) => {
        const p = Math.min(1, (t - start) / 1400);
        setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
    io.observe(el);
    return () => io.disconnect();
  }, [to]);
  return (
    <span ref={ref}>
      {n}
      {suffix}
    </span>
  );
}

/** Interactive constellation of "agents" linking to each other and the cursor. */
export function AgentField({ density = 1 }: { density?: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;
    const still = reducedMotion();
    // 1.5x is visually identical for thin lines and costs ~45% fewer pixels than 2x.
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const mouse = { x: -9999, y: -9999 };
    let w = 0;
    let h = 0;
    let raf = 0;
    let visible = true;
    let running = false;

    // Struct-of-arrays: far less GC/pointer chasing than an array of objects.
    let count = 0;
    let xs = new Float32Array(0);
    let ys = new Float32Array(0);
    let vxs = new Float32Array(0);
    let vys = new Float32Array(0);
    let big = new Uint8Array(0);
    type Pulse = { a: number; b: number; t: number };
    let pulses: Pulse[] = [];

    const LINK = 130;
    const LINK2 = LINK * LINK;
    const MOUSE = 180;
    const MOUSE2 = MOUSE * MOUSE;
    const PUSH2 = 140 * 140;
    // Lines are grouped into opacity buckets so each bucket is ONE stroke() call
    // instead of one per line — the single biggest cost in the old version.
    const BUCKETS = 6;
    const linkPaths: number[][] = Array.from({ length: BUCKETS }, () => []);
    const mousePaths: number[][] = Array.from({ length: BUCKETS }, () => []);

    const resize = () => {
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      count = Math.round(Math.min(110, (w * h) / 14000) * density);
      xs = new Float32Array(count);
      ys = new Float32Array(count);
      vxs = new Float32Array(count);
      vys = new Float32Array(count);
      big = new Uint8Array(count);
      for (let i = 0; i < count; i++) {
        xs[i] = Math.random() * w;
        ys[i] = Math.random() * h;
        vxs[i] = (Math.random() - 0.5) * 0.35;
        vys[i] = (Math.random() - 0.5) * 0.35;
        big[i] = Math.random() < 0.12 ? 1 : 0;
      }
      pulses = [];
    };

    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      const mx = mouse.x;
      const my = mouse.y;
      if (!still) {
        for (let i = 0; i < count; i++) {
          let x = xs[i] + vxs[i];
          let y = ys[i] + vys[i];
          if (x < 0 || x > w) vxs[i] *= -1;
          if (y < 0 || y > h) vys[i] *= -1;
          const dx = x - mx;
          const dy = y - my;
          const d2 = dx * dx + dy * dy;
          if (d2 < PUSH2 && d2 > 0) {
            const d = Math.sqrt(d2);
            x += (dx / d) * 0.6;
            y += (dy / d) * 0.6;
          }
          xs[i] = x;
          ys[i] = y;
        }
      }
      for (let b = 0; b < BUCKETS; b++) {
        linkPaths[b].length = 0;
        mousePaths[b].length = 0;
      }
      const spawn = !still && pulses.length < 14;
      for (let i = 0; i < count; i++) {
        const ax = xs[i];
        const ay = ys[i];
        for (let j = i + 1; j < count; j++) {
          const dx = ax - xs[j];
          if (dx > LINK || dx < -LINK) continue; // cheap reject before multiply
          const dy = ay - ys[j];
          if (dy > LINK || dy < -LINK) continue;
          const d2 = dx * dx + dy * dy;
          if (d2 >= LINK2) continue;
          const strength = 1 - Math.sqrt(d2) / LINK;
          const bucket = Math.min(BUCKETS - 1, (strength * BUCKETS) | 0);
          linkPaths[bucket].push(ax, ay, xs[j], ys[j]);
          if (spawn && Math.random() < 0.0009) pulses.push({ a: i, b: j, t: 0 });
        }
        const mdx = ax - mx;
        const mdy = ay - my;
        const md2 = mdx * mdx + mdy * mdy;
        if (md2 < MOUSE2) {
          const strength = 1 - Math.sqrt(md2) / MOUSE;
          mousePaths[Math.min(BUCKETS - 1, (strength * BUCKETS) | 0)].push(ax, ay);
        }
      }
      ctx.lineWidth = 1;
      for (let b = 0; b < BUCKETS; b++) {
        const segs = linkPaths[b];
        if (segs.length) {
          ctx.strokeStyle = `rgba(255,255,255,${(((b + 0.5) / BUCKETS) * 0.22).toFixed(3)})`;
          ctx.beginPath();
          for (let k = 0; k < segs.length; k += 4) {
            ctx.moveTo(segs[k], segs[k + 1]);
            ctx.lineTo(segs[k + 2], segs[k + 3]);
          }
          ctx.stroke();
        }
        const ms = mousePaths[b];
        if (ms.length) {
          ctx.strokeStyle = `rgba(255,255,255,${(((b + 0.5) / BUCKETS) * 0.5).toFixed(3)})`;
          ctx.beginPath();
          for (let k = 0; k < ms.length; k += 2) {
            ctx.moveTo(ms[k], ms[k + 1]);
            ctx.lineTo(mx, my);
          }
          ctx.stroke();
        }
      }
      // "messages" travelling along links — one batched fill
      if (pulses.length) {
        ctx.fillStyle = "#fff";
        ctx.beginPath();
        pulses = pulses.filter((p) => {
          p.t += 0.018;
          if (p.a >= count || p.b >= count || p.t >= 1) return false;
          const x = xs[p.a] + (xs[p.b] - xs[p.a]) * p.t;
          const y = ys[p.a] + (ys[p.b] - ys[p.a]) * p.t;
          ctx.moveTo(x + 2, y);
          ctx.arc(x, y, 2, 0, Math.PI * 2);
          return true;
        });
        ctx.fill();
      }
      // nodes: three batched draws instead of one per node
      ctx.fillStyle = "rgba(255,255,255,0.7)";
      ctx.beginPath();
      for (let i = 0; i < count; i++) {
        if (big[i]) continue;
        ctx.moveTo(xs[i] + 1.3, ys[i]);
        ctx.arc(xs[i], ys[i], 1.3, 0, Math.PI * 2);
      }
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      for (let i = 0; i < count; i++) {
        if (!big[i]) continue;
        ctx.moveTo(xs[i] + 2.6, ys[i]);
        ctx.arc(xs[i], ys[i], 2.6, 0, Math.PI * 2);
      }
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.25)";
      ctx.beginPath();
      for (let i = 0; i < count; i++) {
        if (!big[i]) continue;
        ctx.moveTo(xs[i] + 7, ys[i]);
        ctx.arc(xs[i], ys[i], 7, 0, Math.PI * 2);
      }
      ctx.stroke();

      if (running) raf = requestAnimationFrame(draw);
    };

    // Only animate while the hero is on screen AND the tab is visible.
    const start = () => {
      if (running || still || !visible || document.hidden) return;
      running = true;
      raf = requestAnimationFrame(draw);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };
    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) start();
      else stop();
    });
    io.observe(canvas);
    const onVisibility = () => (document.hidden ? stop() : start());

    const onMove = (e: PointerEvent) => {
      if (!running) return;
      const rect = canvas.getBoundingClientRect();
      mouse.x = e.clientX - rect.left;
      mouse.y = e.clientY - rect.top;
    };
    const onLeave = () => {
      mouse.x = mouse.y = -9999;
    };
    let resizeTimer = 0;
    const onResize = () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        resize();
        if (!running) draw();
      }, 150);
    };
    resize();
    draw(); // first frame (also the only frame with reduced motion)
    start();
    window.addEventListener("resize", onResize);
    window.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      io.disconnect();
      window.clearTimeout(resizeTimer);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [density]);
  return <canvas ref={canvasRef} className="s-field" aria-hidden />;
}

/** Custom cursor: a dot plus a lagging ring that grows over interactive elements. */
export function Cursor() {
  const dot = useRef<HTMLDivElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (reducedMotion() || !window.matchMedia("(pointer: fine)").matches) return;
    document.documentElement.classList.add("s-has-cursor");
    const pos = { x: -100, y: -100 };
    const lag = { x: -100, y: -100 };
    let raf = 0;
    let looping = false;
    let lastTarget: EventTarget | null = null;
    const loop = () => {
      lag.x += (pos.x - lag.x) * 0.18;
      lag.y += (pos.y - lag.y) * 0.18;
      if (dot.current) dot.current.style.transform = `translate3d(${pos.x}px, ${pos.y}px, 0)`;
      if (ring.current) ring.current.style.transform = `translate3d(${lag.x}px, ${lag.y}px, 0)`;
      // Stop the loop once the ring has caught up: zero work while the mouse is idle.
      if (Math.abs(pos.x - lag.x) < 0.1 && Math.abs(pos.y - lag.y) < 0.1) {
        looping = false;
        return;
      }
      raf = requestAnimationFrame(loop);
    };
    const move = (e: PointerEvent) => {
      pos.x = e.clientX;
      pos.y = e.clientY;
      if (e.target !== lastTarget) {
        lastTarget = e.target;
        const target = e.target as HTMLElement;
        ring.current?.classList.toggle(
          "is-hover",
          !!target.closest?.("a,button,input,textarea,select,[data-hover]"),
        );
      }
      if (!looping) {
        looping = true;
        raf = requestAnimationFrame(loop);
      }
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => {
      document.documentElement.classList.remove("s-has-cursor");
      window.removeEventListener("pointermove", move);
      cancelAnimationFrame(raf);
    };
  }, []);
  return (
    <>
      <div ref={ring} className="s-cursor-ring" aria-hidden />
      <div ref={dot} className="s-cursor-dot" aria-hidden />
    </>
  );
}

/** Card that tilts toward the pointer and shows a moving spotlight. */
export function TiltCard({
  children,
  className = "",
  onClick,
}: {
  children: ReactNode;
  className?: string;
  onClick?: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const frame = useRef(0);
  const onMove = (e: React.PointerEvent) => {
    const el = ref.current;
    if (!el || reducedMotion()) return;
    const { clientX, clientY } = e;
    // At most one style write per frame, however many pointer events arrive.
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const r = el.getBoundingClientRect();
      const px = (clientX - r.left) / r.width;
      const py = (clientY - r.top) / r.height;
      el.style.setProperty("--mx", `${px * 100}%`);
      el.style.setProperty("--my", `${py * 100}%`);
      el.style.transform = `perspective(900px) rotateX(${(0.5 - py) * 6}deg) rotateY(${(px - 0.5) * 8}deg)`;
    });
  };
  const reset = () => {
    cancelAnimationFrame(frame.current);
    if (ref.current) ref.current.style.transform = "";
  };
  const interactive = !!onClick;
  return (
    <div
      ref={ref}
      className={`s-tilt ${className}`}
      onPointerMove={onMove}
      onPointerLeave={reset}
      onClick={onClick}
      role={interactive ? "button" : undefined}
      tabIndex={interactive ? 0 : undefined}
      onKeyDown={interactive ? (e) => (e.key === "Enter" || e.key === " ") && onClick?.() : undefined}
    >
      {children}
    </div>
  );
}

/** Copy-to-clipboard button with feedback. */
export function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="s-copy"
      onClick={async () => {
        await navigator.clipboard.writeText(value);
        setDone(true);
        setTimeout(() => setDone(false), 1400);
      }}
    >
      {done ? "Copied ✓" : label}
    </button>
  );
}
