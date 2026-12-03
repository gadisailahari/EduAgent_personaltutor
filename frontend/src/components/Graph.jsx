// Plots y = f(x) as SVG. Expressions use x, + - * / ^, sin cos tan sqrt log ln exp abs, pi, e.
import { useMemo } from "react";

const ALLOWED = /^[0-9x+\-*/^().,\s a-z]*$/;
const FUNCS = { sin: "Math.sin", cos: "Math.cos", tan: "Math.tan", sqrt: "Math.sqrt", log: "Math.log10",
  ln: "Math.log", exp: "Math.exp", abs: "Math.abs", pi: "Math.PI", e: "Math.E", x: "x" };

export function compile(expr) {
  const s = String(expr).toLowerCase().trim();
  if (!ALLOWED.test(s)) return null;
  const words = s.match(/[a-z]+/g) || [];
  if (words.some((w) => !(w in FUNCS))) return null;
  let js = s.replace(/\^/g, "**")
    .replace(/(\d)\s*(x|\(|[a-z])/g, "$1*$2")           // 2x -> 2*x
    .replace(/\)\s*(\(|x|\d|[a-z])/g, ")*$1")            // )(  -> )*(
    .replace(/\bx\s*(\(|\d)/g, "x*$1")                   // x( -> x*(
    .replace(/[a-z]+/g, (w) => FUNCS[w]);
  try {
    const f = new Function("x", `"use strict"; return (${js});`);
    f(1);
    return f;
  } catch { return null; }
}

const COLORS = ["#f6e27a", "#ff9db4", "#8fd3ff", "#9ff0c4"]; // chalk yellow, pink, blue, mint

export default function Graph({ functions = [], x = [-5, 5] }) {
  const W = 520, H = 320, P = 34;
  const plot = useMemo(() => {
    const [x0, x1] = x;
    const series = functions.map((f) => ({ ...f, fn: compile(f.expr) })).filter((f) => f.fn);
    const N = 320;
    const pts = series.map((f) => Array.from({ length: N + 1 }, (_, i) => {
      const xv = x0 + ((x1 - x0) * i) / N;
      let yv; try { yv = f.fn(xv); } catch { yv = NaN; }
      return [xv, Number.isFinite(yv) ? yv : NaN];
    }));
    const ys = pts.flat().map((p) => p[1]).filter(Number.isFinite).sort((a, b) => a - b);
    let y0 = ys.length ? ys[Math.floor(ys.length * 0.03)] : -5;
    let y1 = ys.length ? ys[Math.ceil(ys.length * 0.97) - 1] : 5;
    y0 = Math.min(y0, 0); y1 = Math.max(y1, 0);
    if (y1 - y0 < 1e-6) { y0 -= 1; y1 += 1; }
    const pad = (y1 - y0) * 0.08; y0 -= pad; y1 += pad;
    const sx = (v) => P + ((v - x0) / (x1 - x0)) * (W - 2 * P);
    const sy = (v) => H - P - ((v - y0) / (y1 - y0)) * (H - 2 * P);
    const paths = pts.map((arr) => {
      let d = "", pen = false;
      arr.forEach(([xv, yv], i) => {
        const jump = i > 0 && Math.abs(yv - arr[i - 1][1]) > (y1 - y0) * 0.9;
        if (!Number.isFinite(yv) || yv < y0 - (y1 - y0) || yv > y1 + (y1 - y0) || jump) { pen = false; return; }
        d += `${pen ? "L" : "M"}${sx(xv).toFixed(1)},${sy(yv).toFixed(1)} `; pen = true;
      });
      return d;
    });
    const ticks = (a, b) => { const step = niceStep((b - a) / 8); const out = []; for (let v = Math.ceil(a / step) * step; v <= b + 1e-9; v += step) out.push(+v.toFixed(6)); return out; };
    return { series, paths, sx, sy, xt: ticks(x0, x1), yt: ticks(y0, y1), x0, x1, y0, y1 };
  }, [functions, x]);

  if (!plot.series.length) return <div className="board-fallback">Couldn't draw this graph.</div>;
  const { sx, sy } = plot;
  return (
    <figure className="graph">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={plot.series.map((s) => s.label).join(", ")}>
        {plot.xt.map((v) => <line key={"gx" + v} x1={sx(v)} x2={sx(v)} y1={P} y2={H - P} className="grid" />)}
        {plot.yt.map((v) => <line key={"gy" + v} y1={sy(v)} y2={sy(v)} x1={P} x2={W - P} className="grid" />)}
        {plot.y0 <= 0 && plot.y1 >= 0 && <line x1={P} x2={W - P} y1={sy(0)} y2={sy(0)} className="axis" />}
        {plot.x0 <= 0 && plot.x1 >= 0 && <line y1={P} y2={H - P} x1={sx(0)} x2={sx(0)} className="axis" />}
        {plot.xt.map((v) => <text key={"tx" + v} x={sx(v)} y={H - P + 16} className="tick" textAnchor="middle">{fmt(v)}</text>)}
        {plot.yt.map((v) => <text key={"ty" + v} x={P - 6} y={sy(v) + 4} className="tick" textAnchor="end">{fmt(v)}</text>)}
        {plot.paths.map((d, i) => <path key={i} d={d} className="curve" stroke={COLORS[i % COLORS.length]} />)}
      </svg>
      <figcaption>{plot.series.map((s, i) => <span key={i} style={{ color: COLORS[i % COLORS.length] }}>━ {s.label}</span>)}</figcaption>
    </figure>
  );
}

function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-9))));
  const n = raw / p;
  return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p;
}
function fmt(v) { return Math.abs(v) >= 1000 ? v.toExponential(0) : +v.toFixed(2); }
