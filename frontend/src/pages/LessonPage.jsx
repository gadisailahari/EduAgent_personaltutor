import { prettyTopic } from "../topic.js";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { navigate } from "../router.js";
import LessonPlayer from "../components/LessonPlayer.jsx";

const TIPS = ["Reading your notes…", "Planning the lesson…", "Working out examples…", "Sketching diagrams…", "Getting the markers ready…"];

export default function LessonPage({ id, topic, q }) {
  const [mod, setMod] = useState(null);
  const [lesson, setLesson] = useState(null);
  const [error, setError] = useState("");
  const [limited, setLimited] = useState(false);
  const [limitKind, setLimitKind] = useState("");
  const [tip, setTip] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setLesson(null); setError("");
    api.module(id).then((r) => alive && setMod(r.module)).catch(() => {});
    api.lesson(id, topic || "", q || "").then((r) => alive && setLesson(r.lesson)).catch((e) => { if (alive) { setError(e.message); setLimited(e.status === 402); setLimitKind(e.limit || ""); } });
    const t = setInterval(() => setTip((x) => (x + 1) % TIPS.length), 2600);
    return () => { alive = false; clearInterval(t); };
  }, [id, topic, q, attempt]);

  const teacher = mod?.teacher;
  if (error) return (
    <div className="page"><div className="card center-card">
      <h2>{!limited ? "Couldn't start the lesson" : limitKind === "no_notes" ? "📄 Add your notes first" : limitKind === "teacher" ? "🔒 Teacher not on your plan" : "🔋 AI allowance reached"}</h2><p className={limited ? "muted" : "error-text"}>{error}</p>
      <div className="row center">{!limited && <button className="btn primary" onClick={() => setAttempt((a) => a + 1)}>Try again</button>}
        {limitKind === "no_notes" && <button className="btn primary" onClick={() => navigate(`/m/${id}/material`)}>＋ Add notes</button>}
        {limitKind === "teacher" && <button className="btn primary" onClick={() => navigate(`/m/${id}/settings`)}>Switch teacher</button>}
        {limited && <a className={`btn ${limitKind === "no_notes" || limitKind === "teacher" ? "" : "primary"}`} href="#/plans">⭐ See plans</a>}
        <button className="btn ghost" onClick={() => navigate(`/m/${id}`)}>Back</button></div>
    </div></div>
  );
  if (!lesson) return (
    <div className="page"><div className="card center-card preparing">
      <span className="avatar xl bounce">{teacher?.emoji || "🎓"}</span>
      <h2>{teacher ? `${teacher.name} is preparing your lesson` : "Preparing your lesson"}</h2>
      <p className="muted">{topic ? prettyTopic(topic) : q}</p>
      <div className="sketch"><i /><i /><i /><i /></div>
      <p className="muted small">{TIPS[tip]} This usually takes 20–40 seconds.</p>
    </div></div>
  );

  const nextTopic = mod?.topics_list?.find((t) => t.status === "next" && t.topic !== lesson.topic)?.topic;
  return (
    <div className="page lesson-page">
      <LessonPlayer lesson={lesson} moduleId={id} teacher={lesson.mode === "notes" ? { name: "Your notes", emoji: "📄" } : teacher}
        onExit={() => navigate(`/m/${id}`)}
        onQuiz={() => navigate(`/m/${id}/quiz`, { topic: lesson.topic })}
        onNewLesson={nextTopic ? () => navigate(`/m/${id}/lesson`, { topic: nextTopic }) : null} />
    </div>
  );
}
