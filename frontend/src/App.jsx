import { useEffect, useState } from "react";
import { api } from "./api.js";
import { useRoute, href } from "./router.js";
import Landing from "./pages/Landing.jsx";
import { Login, Welcome } from "./pages/Gate.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import ModulePage from "./pages/ModulePage.jsx";
import LessonPage from "./pages/LessonPage.jsx";
import QuizPage from "./pages/QuizPage.jsx";

export default function App() {
  const route = useRoute();
  const [session, setSession] = useState(null);
  const [teachers, setTeachers] = useState([]);
  const [fatal, setFatal] = useState("");

  const load = () => api.session().then((s) => { setSession(s); setFatal(""); }).catch((e) => setFatal(e.message));
  useEffect(() => {
    load();
    const on = () => load();
    window.addEventListener("eduagent:signin", on);
    return () => window.removeEventListener("eduagent:signin", on);
  }, []);
  useEffect(() => {
    if (session?.authed) api.teachers().then((r) => setTeachers(r.teachers)).catch(() => {});
  }, [session?.authed]);

  if (fatal) return <div className="gate"><div className="card gate-card"><h2>Can't reach EduAgent</h2><p className="error-text">{fatal}</p><button className="btn" onClick={load}>Retry</button></div></div>;
  if (!session) return <div className="gate"><span className="spinner big" /></div>;

  const [p0, p1, p2] = route.parts;
  if (!p0) return <Landing session={session} />;
  if (session.auth_required && !session.authed) return <Login onDone={load} />;
  if (!session.learner) return <Welcome onDone={load} />;

  let content;
  if (p0 === "m" && p1 && p2 === "lesson") content = <LessonPage key={route.query.topic + route.query.q} id={p1} topic={route.query.topic} q={route.query.q} />;
  else if (p0 === "m" && p1 && p2 === "quiz") content = <QuizPage key={route.query.topic} id={p1} topic={route.query.topic} />;
  else if (p0 === "m" && p1) content = <ModulePage id={p1} tab={p2 || "learn"} session={session} teachers={teachers} />;
  else content = <Dashboard session={session} teachers={teachers} />;

  return <Shell session={session} onChanged={load}>{content}</Shell>;
}

function Shell({ session, onChanged, children }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="shell">
      <header className="topbar">
        <a className="logo" href={href("/app")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <div className="row">
          <a className="btn ghost sm" href={href("/app")}>My modules</a>
          <button className="btn ghost sm" onClick={() => setOpen(true)}>👤 {session.learner.name}</button>
        </div>
      </header>
      {!session.ai_ready && (
        <div className="banner">🔑 <b>No AI key is set</b>, so teachers can't teach yet. Add <code>ANTHROPIC_API_KEY</code> in Railway → tutor → Variables (or in your local <code>.env</code>).</div>
      )}
      <main>{children}</main>
      {open && <SettingsModal session={session} onClose={() => setOpen(false)} onChanged={onChanged} />}
    </div>
  );
}

function SettingsModal({ session, onClose, onChanged }) {
  const [s, setS] = useState(null); const [name, setName] = useState(session.learner.name); const [msg, setMsg] = useState("");
  useEffect(() => { api.settings().then(setS).catch(() => {}); }, []);
  if (!s) return null;
  return (
    <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal card">
        <h2>Settings</h2>
        <label>Your name</label><input value={name} onChange={(e) => setName(e.target.value)} />
        <label>Your level</label>
        <div className="seg">{["beginner", "intermediate", "advanced"].map((l) =>
          <button key={l} className={s.learner?.level === l ? "on" : ""} onClick={() => setS({ ...s, learner: { ...s.learner, level: l } })}>{l}</button>)}</div>
        <label>Questions per quiz: {s.quiz_length}</label>
        <input type="range" min="3" max="10" value={s.quiz_length} onChange={(e) => setS({ ...s, quiz_length: +e.target.value })} />
        <p className="muted small">Storage: {session.storage === "postgres" ? "Postgres database" : "local SQLite file"} · AI: {session.ai_ready ? session.provider : "not set"}</p>
        {msg && <div className="error-text">{msg}</div>}
        <div className="row between">
          {session.auth_required ? <button className="btn ghost" onClick={async () => { await api.logout(); location.hash = ""; location.reload(); }}>Sign out</button> : <span />}
          <div className="row"><button className="btn ghost" onClick={onClose}>Cancel</button>
            <button className="btn primary" onClick={async () => {
              try {
                await api.saveSettings({ quiz_length: s.quiz_length, level: s.learner?.level });
                if (name.trim() && name !== session.learner.name) await api.saveLearner(name, s.learner?.level);
                onChanged(); onClose();
              } catch (e) { setMsg(e.message); }
            }}>Save</button></div>
        </div>
      </div>
    </div>
  );
}
