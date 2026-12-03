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
        darkMode: true,
        themeVariables: { background: "transparent", primaryColor: "#25443a", primaryBorderColor: "#f6e27a",
          primaryTextColor: "#f4f1e6", secondaryColor: "#2b4a40", tertiaryColor: "#2b4a40", lineColor: "#f4f1e6",
          textColor: "#f4f1e6", edgeLabelBackground: "#1f3a31", clusterBkg: "transparent", fontSize: "21px",
          actorBkg: "#25443a", actorBorder: "#f6e27a", actorTextColor: "#f4f1e6", signalColor: "#f4f1e6", signalTextColor: "#f4f1e6",
          noteBkgColor: "#3d3a1f", noteTextColor: "#f6e27a" } });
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
