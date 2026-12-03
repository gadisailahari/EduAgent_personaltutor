// Draws a Mermaid diagram. Mermaid is large, so it's loaded only when a diagram first appears.
import { useEffect, useState } from "react";

let loader = null;
let counter = 0;
function getMermaid() {
  if (!loader) {
    loader = import("mermaid").then((mod) => {
      const m = mod.default;
      m.initialize({ startOnLoad: false, securityLevel: "strict", theme: "base",
        fontFamily: "Caveat, 'Comic Sans MS', cursive",
        themeVariables: { primaryColor: "#fff7d6", primaryBorderColor: "#2457d6", primaryTextColor: "#1d2433",
          lineColor: "#2457d6", fontSize: "20px" } });
      return m;
    });
  }
  return loader;
}

export default function Mermaid({ code }) {
  const [svg, setSvg] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    setSvg(null); setFailed(false);
    getMermaid()
      .then((m) => m.render(`mmd-${++counter}`, String(code).trim()))
      .then(({ svg }) => alive && setSvg(svg))
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [code]);
  if (failed) return <pre className="board-fallback">{code}</pre>;
  if (!svg) return <div className="diagram loading">Drawing…</div>;
  return <div className="diagram" dangerouslySetInnerHTML={{ __html: svg }} />;
}
