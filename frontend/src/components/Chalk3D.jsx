// Small hand-rolled 3D for the landing page (no 3D library): chalk wireframe shapes on a canvas,
// and a CSS 3D carousel. Both pause off-screen and stay still for people who prefer reduced motion.
import { useEffect, useRef, useState } from "react";

const reduced = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- shapes (vertices + edges)
function icosahedron() {
  const t = (1 + Math.sqrt(5)) / 2;
  const v = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
    [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]].map((p) => p.map((c) => c / 1.9));
  const e = [];
  for (let i = 0; i < v.length; i++) for (let j = i + 1; j < v.length; j++) {
    const d = Math.hypot(v[i][0] - v[j][0], v[i][1] - v[j][1], v[i][2] - v[j][2]);
    if (Math.abs(d - 2 / 1.9) < 0.01) e.push([i, j]);
  }
  return { v, e };
}
function torus(R = 0.75, r = 0.3, a = 16, b = 8) {
  const v = [], e = [];
  for (let i = 0; i < a; i++) for (let j = 0; j < b; j++) {
    const u = (i / a) * Math.PI * 2, w = (j / b) * Math.PI * 2;
    v.push([(R + r * Math.cos(w)) * Math.cos(u), r * Math.sin(w), (R + r * Math.cos(w)) * Math.sin(u)]);
    const k = i * b + j;
    e.push([k, i * b + ((j + 1) % b)], [k, ((i + 1) % a) * b + j]);
  }
  return { v, e };
}
function cube() {
  const v = []; for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) v.push([x * 0.6, y * 0.6, z * 0.6]);
  const e = []; for (let i = 0; i < 8; i++) for (let j = i + 1; j < 8; j++) if ([0, 1, 2].filter((k) => v[i][k] !== v[j][k]).length === 1) e.push([i, j]);
  return { v, e };
}

const SHAPES = [
  { geo: icosahedron(), x: 0.49, y: 0.84, size: 0.085, speed: [0.0021, 0.0034], color: "244,241,230" },
  { geo: torus(), x: 0.50, y: 0.11, size: 0.085, speed: [0.0032, 0.0018], color: "246,226,122", phone: { right: 58, top: 158 } },
  { geo: cube(), x: 0.965, y: 0.92, size: 0.05, speed: [0.0026, 0.0041], color: "159,240,196" },
];

// ---------------------------------------------------------------- chalk wireframes on a canvas
export function ChalkShapes() {
  const ref = useRef(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const ctx = c.getContext("2d");
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    let w = 0, h = 0, raf, visible = true, t = 0;
    const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
    const resize = () => { w = c.clientWidth; h = c.clientHeight; c.width = w * dpr; c.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); };
    resize();
    const still = reduced();
    const onMove = (e) => { mouse.tx = (e.clientX / window.innerWidth - 0.5) * 0.9; mouse.ty = (e.clientY / window.innerHeight - 0.5) * 0.9; };

    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      mouse.x += (mouse.tx - mouse.x) * 0.05; mouse.y += (mouse.ty - mouse.y) * 0.05;
      const unit = Math.min(w, h * 1.6);
      SHAPES.forEach((s, n) => {
        const phone = w < 700;
        if (phone && !s.phone) return;                        // just one shape on phones, out of the text's way
        const px = phone ? w - s.phone.right : s.x * w, py = phone ? s.phone.top : s.y * h;
        const ay = t * s.speed[0] * 60 + mouse.x, ax = t * s.speed[1] * 60 + mouse.y;
        const cy = Math.cos(ay), sy = Math.sin(ay), cx = Math.cos(ax), sx = Math.sin(ax);
        const bob = Math.sin(t * 0.02 + n * 2) * 6;
        const size = phone ? 42 : unit * s.size;
        const pts = s.geo.v.map(([x, y, z]) => {
          const x1 = x * cy + z * sy, z1 = -x * sy + z * cy;          // rotate around Y
          const y2 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;         // rotate around X
          const f = 3.2 / (3.2 + z2);                                  // perspective
          return [px + x1 * size * f, py + y2 * size * f + bob, z2];
        });
        ctx.lineCap = "round";
        for (const [i, j] of s.geo.e) {
          const depth = (pts[i][2] + pts[j][2]) / 2;                   // nearer edges are brighter and thicker
          const a = 0.10 + 0.22 * (1 - (depth + 1) / 2);
          ctx.strokeStyle = `rgba(${s.color},${a.toFixed(3)})`;
          ctx.lineWidth = 1 + (1 - (depth + 1) / 2) * 1.2;
          ctx.beginPath(); ctx.moveTo(pts[i][0], pts[i][1]); ctx.lineTo(pts[j][0], pts[j][1]); ctx.stroke();
        }
        for (const p of pts) {                                       // chalk dots at the corners
          ctx.fillStyle = `rgba(${s.color},${(0.18 + 0.3 * (1 - (p[2] + 1) / 2)).toFixed(3)})`;
          ctx.beginPath(); ctx.arc(p[0], p[1], 1.6, 0, Math.PI * 2); ctx.fill();
        }
      });
      t += 1;
      if (visible && !still) raf = requestAnimationFrame(draw);
    };
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      cancelAnimationFrame(raf);
      if (visible) raf = requestAnimationFrame(draw);
    });
    io.observe(c);
    window.addEventListener("resize", resize);
    if (!still) window.addEventListener("pointermove", onMove, { passive: true });
    raf = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(raf); io.disconnect(); window.removeEventListener("resize", resize); window.removeEventListener("pointermove", onMove); };
  }, []);
  return <canvas ref={ref} className="chalk-shapes" aria-hidden="true" />;
}

// ---------------------------------------------------------------- 3D carousel (CSS transforms)
export function Carousel3D({ items, render, label }) {
  const n = items.length, step = 360 / n;
  const [angle, setAngle] = useState(0);
  const [paused, setPaused] = useState(false);
  const drag = useRef(null);
  const box = useRef(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    const io = new IntersectionObserver(([e]) => setInView(e.isIntersecting), { threshold: 0.2 });
    if (box.current) io.observe(box.current);
    return () => io.disconnect();
  }, []);
  useEffect(() => {                                   // slow auto-spin that settles on each teacher
    if (paused || !inView || reduced()) return;
    const t = setInterval(() => setAngle((a) => a - step), 3600);
    return () => clearInterval(t);
  }, [paused, inView, step]);

  const front = ((Math.round(-angle / step) % n) + n) % n;
  const go = (d) => setAngle((a) => Math.round((a - d * step) / step) * step);
  const down = (e) => { drag.current = { x: e.clientX, a: angle, moved: false }; setPaused(true); e.currentTarget.setPointerCapture?.(e.pointerId); };
  const move = (e) => {
    if (!drag.current) return;
    const dx = e.clientX - drag.current.x;
    if (Math.abs(dx) > 4) drag.current.moved = true;
    setAngle(drag.current.a + dx * 0.35);
  };
  const up = () => {
    if (!drag.current) return;
    drag.current = null;
    setAngle((a) => Math.round(a / step) * step);    // snap to the nearest teacher
    setTimeout(() => setPaused(false), 2500);
  };

  return (
    <div className="c3d" ref={box} onMouseEnter={() => setPaused(true)} onMouseLeave={() => { if (!drag.current) setPaused(false); }}>
      <div className="c3d-stage" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        role="region" aria-roledescription="carousel" aria-label="Teachers">
        <div className={`c3d-ring ${drag.current ? "dragging" : ""}`} style={{ transform: `translateZ(calc(-1 * var(--r))) rotateY(${angle}deg)` }}>
          {items.map((it, i) => {
            const rel = ((i * step + angle) % 360 + 540) % 360 - 180;          // -180..180, 0 = facing you
            const near = Math.cos((rel * Math.PI) / 180);
            return (
              <div key={i} className={`c3d-card ${i === front ? "front" : ""}`} aria-hidden={i !== front}
                style={{ transform: `rotateY(${i * step}deg) translateZ(var(--r)) rotateY(${-rel * 0.6}deg)`, opacity: 0.35 + 0.65 * Math.max(0, near), filter: `brightness(${0.55 + 0.45 * Math.max(0, near)})` }}
                onClick={() => { if (!drag.current?.moved) setAngle((a) => a - rel); }}>
                {render(it, i === front)}
              </div>
            );
          })}
        </div>
      </div>
      <div className="c3d-controls">
        <button aria-label="Previous teacher" onClick={() => go(-1)}>←</button>
        <div className="c3d-dots">{items.map((_, i) => <button key={i} aria-label={`Show teacher ${i + 1}`} className={i === front ? "on" : ""}
          onClick={() => { const rel = ((i * step + angle) % 360 + 540) % 360 - 180; setAngle((a) => a - rel); }} />)}</div>
        <button aria-label="Next teacher" onClick={() => go(1)}>→</button>
      </div>
      <p className="sr-only" aria-live="polite">{label?.(items[front])}</p>
    </div>
  );
}
