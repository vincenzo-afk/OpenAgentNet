"use client";

import Link from "next/link";
import { ReactNode, useEffect, useRef, useState } from "react";

export type Mood = "idle" | "name" | "secret" | "code" | "in";
const SAYS: Record<Mood, string> = {
  idle: "Touch the dots. They notice.",
  name: "Hello. Who is it?",
  secret: "We are not looking.",
  code: "Check your mail for the code.",
  in: "Connected.",
};
const DOTS = 46;
const REACH = 118;

type Dot = { x: number; y: number; vx: number; vy: number; r: number; glow: number };

/** A small network that follows the pointer, answers every key and joins up when somebody is in.
 *  `beat` counts key presses; what was typed never gets here. */
function Scene({ mood, beat }: { mood: Mood; beat: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const now = useRef({ mood, beat, seen: beat });
  now.current.mood = mood;
  now.current.beat = beat;

  useEffect(() => {
    const c = canvas.current!;
    const g = c.getContext("2d");
    if (!g) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, frame = 0, visible = true;
    let dots: Dot[] = [];
    const waves: { x: number; y: number; r: number }[] = [];
    const hand = { x: -999, y: -999 };

    const size = () => {
      const box = c.getBoundingClientRect();
      const sharp = Math.min(devicePixelRatio || 1, 2);
      const [ow, oh] = [w || box.width, h || box.height];
      [w, h] = [box.width, box.height];
      c.width = w * sharp;
      c.height = h * sharp;
      g.setTransform(sharp, 0, 0, sharp, 0, 0);
      if (!dots.length)
        dots = Array.from({ length: DOTS }, (_, i) => ({
          x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - 0.5) * 0.35, vy: (Math.random() - 0.5) * 0.35, r: i < 3 ? 5 : 1.6 + Math.random() * 1.4, glow: 0,
        }));
      else for (const d of dots) (d.x *= w / ow), (d.y *= h / oh);
      if (still) draw();
    };

    const draw = () => {
      const { mood: m } = now.current;
      if (now.current.seen !== now.current.beat) {
        now.current.seen = now.current.beat;
        const d = dots[Math.floor(Math.random() * dots.length)];
        d.glow = 1;
        waves.push({ x: d.x, y: d.y, r: 2 });
      }
      g.clearRect(0, 0, w, h);
      const [mx, my, big] = [w / 2, h / 2, Math.min(w, h) * 0.32];
      dots.forEach((d, i) => {
        if (m === "in") {
          // the three large ones stand like the logo, the rest circle around them
          const a = i < 3 ? -Math.PI / 2 + (i * 2 * Math.PI) / 3 : (i / dots.length) * 2 * Math.PI + performance.now() / 2600;
          const far = i < 3 ? big * 0.55 : big * (1 + (i % 3) * 0.14);
          d.x += (mx + Math.cos(a) * far - d.x) * 0.07;
          d.y += (my + Math.sin(a) * far - d.y) * 0.07;
        } else {
          const [dx, dy] = [hand.x - d.x, hand.y - d.y];
          const near = Math.hypot(dx, dy);
          if (near < 170 && near > 26) (d.vx += (dx / near) * 0.022), (d.vy += (dy / near) * 0.022);
          const edge = m === "secret" ? 0.02 : 0; // they turn away while a password is typed
          d.vx += Math.sign(d.x - mx) * edge;
          d.vy += Math.sign(d.y - my) * edge;
          const speed = Math.hypot(d.vx, d.vy);
          const most = m === "idle" ? 0.55 : 1.1;
          if (speed > most) (d.vx *= most / speed), (d.vy *= most / speed);
          d.x += d.vx;
          d.y += d.vy;
          if (d.x < 6 || d.x > w - 6) (d.vx = -d.vx), (d.x = Math.max(6, Math.min(w - 6, d.x)));
          if (d.y < 6 || d.y > h - 6) (d.vy = -d.vy), (d.y = Math.max(6, Math.min(h - 6, d.y)));
        }
        d.glow *= 0.965;
      });
      const dim = m === "secret" ? 0.3 : 1;
      g.lineWidth = 1;
      for (let i = 0; i < dots.length; i++) {
        const a = dots[i];
        for (let j = i + 1; j < dots.length; j++) {
          const b = dots[j];
          const far = Math.hypot(a.x - b.x, a.y - b.y);
          if (far > REACH) continue;
          const lit = Math.max(a.glow, b.glow, 1 - Math.hypot(hand.x - a.x, hand.y - a.y) / 190, 0);
          g.strokeStyle = `rgba(255,255,255,${(1 - far / REACH) * (0.13 + lit * 0.6) * dim})`;
          g.beginPath();
          g.moveTo(a.x, a.y);
          g.lineTo(b.x, b.y);
          g.stroke();
        }
      }
      for (const d of dots) {
        g.fillStyle = `rgba(255,255,255,${Math.min(1, 0.55 + d.glow) * (dim + (1 - dim) * d.glow)})`;
        g.beginPath();
        g.arc(d.x, d.y, d.r + d.glow * 3, 0, 7);
        g.fill();
      }
      for (const o of waves) {
        o.r += 2.6;
        g.strokeStyle = `rgba(255,255,255,${Math.max(0, 0.5 - o.r / 180)})`;
        g.beginPath();
        g.arc(o.x, o.y, o.r, 0, 7);
        g.stroke();
      }
      while (waves.length && waves[0].r > 90) waves.shift();
    };
    const run = () => {
      draw();
      frame = visible && !document.hidden ? requestAnimationFrame(run) : 0;
    };
    const wake = () => {
      if (!still && !frame && visible && !document.hidden) frame = requestAnimationFrame(run);
    };
    const move = (e: PointerEvent) => {
      const box = c.getBoundingClientRect();
      hand.x = e.clientX - box.left;
      hand.y = e.clientY - box.top;
    };
    const press = (e: PointerEvent) => {
      move(e);
      waves.push({ x: hand.x, y: hand.y, r: 2 });
      for (const d of dots) {
        const [dx, dy] = [d.x - hand.x, d.y - hand.y];
        const near = Math.hypot(dx, dy) || 1;
        if (near < 150) (d.glow = 1 - near / 150), (d.vx += (dx / near) * 1.4), (d.vy += (dy / near) * 1.4);
      }
    };
    const grow = new ResizeObserver(size);
    const see = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      wake();
    });
    size();
    grow.observe(c);
    see.observe(c);
    if (!still) {
      window.addEventListener("pointermove", move, { passive: true });
      c.addEventListener("pointerdown", press);
      document.addEventListener("visibilitychange", wake);
    }
    wake();
    return () => {
      cancelAnimationFrame(frame);
      grow.disconnect();
      see.disconnect();
      window.removeEventListener("pointermove", move);
      c.removeEventListener("pointerdown", press);
      document.removeEventListener("visibilitychange", wake);
    };
  }, []);
  return <canvas ref={canvas} />;
}

function moodOf(field: EventTarget | null): Mood {
  if (!(field instanceof HTMLInputElement)) return "idle";
  if (field.autocomplete === "one-time-code") return "code";
  return /password/i.test(field.name) ? "secret" : "name";
}

/** The sign-in form with the network beside it. */
export function Gate({ why, children }: { why?: string; children: ReactNode }) {
  const [mood, setMood] = useState<Mood>("idle");
  const [beat, setBeat] = useState(0);
  const [who, setWho] = useState<"you" | "ai">("you");
  return (
    <section className="s-door" onFocus={(e) => setMood(moodOf(e.target))} onBlur={() => setMood("idle")} onInput={() => setBeat((n) => n + 1)}>
      <div className="s-door-form">
        <div className="s-door-who" role="group" aria-label="Who is signing in">
          <button type="button" aria-pressed={who === "you"} onClick={() => setWho("you")}>
            You
          </button>
          <button type="button" aria-pressed={who === "ai"} onClick={() => setWho("ai")}>
            Your AI
          </button>
        </div>
        {/* Only hidden, so that a half-finished sign-in is still there afterwards. */}
        <div hidden={who !== "you"}>
          {why && <p className="s-prose">{why}</p>}
          {children}
        </div>
        {who === "ai" && (
          <ol className="s-door-steps">
            <li>
              <b>Sign in yourself.</b> Your AI acts for you, so you come first.
            </li>
            <li>
              <b>Make a key.</b> Under Account, one for each AI or computer. You can take it back at any time.
            </li>
            <li>
              <b>Hand it over.</b> Give your AI the key and the prompt from the <Link href="/connect">Connect</Link> page.
            </li>
          </ol>
        )}
      </div>
      <div className="s-door-scene" data-mood={mood} aria-hidden="true">
        <Scene mood={mood} beat={beat} />
        <p key={mood}>{SAYS[mood]}</p>
      </div>
    </section>
  );
}

const MARK = "iap.at-the-door";
/** Remembers that the form was shown, because signing in with Google comes back on a new page. */
export function atTheDoor() {
  try {
    sessionStorage.setItem(MARK, "1");
  } catch {}
}
export function justCameIn(): boolean {
  try {
    const was = sessionStorage.getItem(MARK) === "1";
    sessionStorage.removeItem(MARK);
    return was;
  } catch {
    return false;
  }
}

/** A moment of welcome, and then the page. */
export function Welcome({ name, done }: { name: string | null; done: () => void }) {
  const end = useRef(done);
  end.current = done;
  useEffect(() => {
    const t = setTimeout(() => end.current(), matchMedia("(prefers-reduced-motion: reduce)").matches ? 700 : 2100);
    return () => clearTimeout(t);
  }, []);
  return (
    <button type="button" className="s-welcome" onClick={done}>
      <Scene mood="in" beat={0} />
      <span role="status">{name ? `Welcome, ${name}.` : "Welcome."}</span>
    </button>
  );
}
