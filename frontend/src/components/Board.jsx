// The blackboard: draws each lesson step's elements, revealing the current step's elements one by one.
import { useEffect, useRef } from "react";
import Rich, { mathHtml } from "./Rich.jsx";
import Graph from "./Graph.jsx";
import Mermaid from "./Mermaid.jsx";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const CALLOUT_ICON = { tip: "lightbulb", warning: "alert", example: "pencil", key: "target" };

export function BoardElement({ el }) {
  switch (el.type) {
    case "heading": return <h2 className="b-heading">{el.text}</h2>;
    case "text": return <Rich className="b-text" text={el.text} />;
    case "math": return <div className="b-math" dangerouslySetInnerHTML={{ __html: mathHtml(el.latex, true) }} />;
    case "list": {
      const Tag = el.ordered ? "ol" : "ul";
      return <Tag className="b-list">{el.items.map((it, i) => <li key={i}><Rich inline text={it} /></li>)}</Tag>;
    }
    case "diagram": return <Mermaid code={el.mermaid} />;
    case "graph": return <Graph functions={el.functions} x={el.x} />;
    case "code": return <pre className="b-code"><span className="lang">{el.language}</span><code>{el.code}</code></pre>;
    case "table": return (
      <div className="b-table-wrap"><table className="b-table">
        <thead><tr>{el.headers.map((h, i) => <th key={i}><Rich inline text={h} /></th>)}</tr></thead>
        <tbody>{el.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}><Rich inline text={c} /></td>)}</tr>)}</tbody>
      </table></div>
    );
    case "callout": return (
      <div className={`b-callout ${el.variant || "tip"}`}>
        <span className="icon"><Icon name={CALLOUT_ICON[el.variant] || "lightbulb"} size={20} /></span><Rich text={el.text} />
      </div>
    );
    default: return null;
  }
}

export default function Board({ steps, current, upto = current, revealed, onJump }) {
  const currentRef = useRef(null);
  const boardRef = useRef(null);
  // Scroll only the board (never the page) so the newest writing stays in view.
  useEffect(() => {
    const board = boardRef.current, el = currentRef.current;
    if (!board || !el) return;
    const t = setTimeout(() => {
      const followBottom = el.offsetTop + el.offsetHeight + 40 - board.clientHeight;
      if (el.offsetTop < board.scrollTop) board.scrollTo({ top: el.offsetTop - 16, behavior: "smooth" });   // jumped back
      else if (followBottom > board.scrollTop) board.scrollTo({ top: followBottom, behavior: "smooth" });   // follow new writing
    }, 60);
    return () => clearTimeout(t);
  }, [current, revealed]);

  return (
    <div className="board" ref={boardRef}>
      {steps.slice(0, Math.max(upto, current) + 1).map((step, si) => {
        const isCur = si === current;
        const els = isCur ? step.board.slice(0, revealed) : step.board;
        return (
          <section key={si} ref={isCur ? currentRef : null}
            className={`b-step ${isCur ? "current" : "past"} ${step.asked ? "asked" : ""}`}>
            <button className="b-step-label" onClick={() => onJump?.(si)} title="Replay this step">
              {step.asked && step.question ? <><Icon name="help" size={16} /> {step.question}</> : step.asked ? step.title : `${si + 1}. ${step.title}`}
            </button>
            {els.map((el, ei) => <div key={ei} className="b-el draw-in"><BoardElement el={el} /></div>)}
          </section>
        );
      })}
    </div>
  );
}
