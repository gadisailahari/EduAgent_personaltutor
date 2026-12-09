import { useEffect, useState } from "react";
import { api } from "./api.js";
import { useRoute, href, navigate } from "./router.js";
import Landing from "./pages/Landing.jsx";
import Auth from "./pages/Gate.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import ModulePage from "./pages/ModulePage.jsx";
import LessonPage from "./pages/LessonPage.jsx";
import QuizPage from "./pages/QuizPage.jsx";
import UsageMeter from "./components/UsageMeter.jsx";
import PlansPage from "./pages/PlansPage.jsx";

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
    if (session?.user) api.teachers().then((r) => setTeachers(r.teachers)).catch(() => {});
  }, [session?.user?.id]);

  if (fatal) return <div className="gate"><div className="card gate-card"><h2>Can't reach EduAgent</h2><p className="error-text">{fatal}</p><button className="btn" onClick={load}>Retry</button></div></div>;
  if (!session) return <div className="gate"><span className="spinner big" /></div>;

  const [p0, p1, p2] = route.parts;
  if (!p0) return <Landing session={session} />;
  if (p0 === "login" || p0 === "signup") {
    if (session.user) { navigate("/app"); return null; }
    return <Auth key={p0} mode={p0} signup={session.signup} onDone={load} />;
  }
  if (!session.user) return <Auth mode="login" signup={session.signup} onDone={load} />;

  let content;
  if (p0 === "m" && p1 && p2 === "lesson") content = <LessonPage key={route.query.topic + route.query.q} id={p1} topic={route.query.topic} q={route.query.q} />;
  else if (p0 === "m" && p1 && p2 === "quiz") content = <QuizPage key={route.query.topic} id={p1} topic={route.query.topic} />;
  else if (p0 === "m" && p1) content = <ModulePage id={p1} tab={p2 || "learn"} session={session} teachers={teachers} />;
  else if (p0 === "plans") content = <PlansPage onChanged={load} />;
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
          {!session.user.is_admin && <a className="btn ghost sm plans-link" href={href("/plans")}>⭐ {session.user.plan === "free" ? "Upgrade" : "Plans"}</a>}
          <button className="btn ghost sm" onClick={() => setOpen(true)}>👤 {session.user.name}</button>
        </div>
      </header>
      {!session.ai_ready && (
        <div className="banner">🔑 <b>No AI key is set</b>, so teachers can't teach yet. Add <code>ANTHROPIC_API_KEY</code> in Railway → tutor → Variables (or in your local <code>.env</code>).</div>
      )}
      <main>{children}</main>
      {open && <AccountModal session={session} onClose={() => setOpen(false)} onChanged={onChanged} />}
    </div>
  );
}

function AccountModal({ session, onClose, onChanged }) {
  const u = session.user;
  const [name, setName] = useState(u.name);
  const [level, setLevel] = useState(u.level);
  const [qlen, setQlen] = useState(u.quiz_length);
  const [pw, setPw] = useState({ current: "", next: "" });
  const [del, setDel] = useState("");
  const [tab, setTab] = useState("profile");
  const [msg, setMsg] = useState(null);

  const run = async (fn, ok) => { setMsg(null); try { await fn(); setMsg({ ok: true, text: ok }); onChanged(); } catch (e) { setMsg({ ok: false, text: e.message }); } };
  const signOut = async () => { await api.logout(); location.hash = ""; location.reload(); };

  return (
    <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal card">
        <div className="row between"><h2 style={{ margin: 0 }}>Your account</h2><button className="icon-btn" onClick={onClose} title="Close">✕</button></div>
        <p className="muted small">{u.email}</p>
        <UsageMeter usage={u.usage} />
        {!u.is_admin && <a className="btn sm" href={href("/plans")} onClick={onClose} style={{ marginBottom: 8 }}>⭐ Change plan</a>}
        <div className="tabs" style={{ margin: "10px 0 6px" }}>
          {[["profile", "Profile"], ["password", "Password"], ["danger", "Delete account"]].map(([k, l]) =>
            <a key={k} className={tab === k ? "on" : ""} href="#" onClick={(e) => { e.preventDefault(); setTab(k); setMsg(null); }}>{l}</a>)}
        </div>
        {tab === "profile" && (<>
          <label>Your name</label><input value={name} onChange={(e) => setName(e.target.value)} />
          <label>Your level</label>
          <div className="seg">{["beginner", "intermediate", "advanced"].map((l) =>
            <button key={l} className={level === l ? "on" : ""} onClick={() => setLevel(l)}>{l}</button>)}</div>
          <label>Questions per quiz: {qlen}</label>
          <input type="range" min="3" max="10" value={qlen} onChange={(e) => setQlen(+e.target.value)} />
          <div className="row between" style={{ marginTop: 18 }}>
            <button className="btn ghost" onClick={signOut}>Log out</button>
            <button className="btn primary" onClick={() => run(() => api.updateMe({ name, level, quiz_length: qlen }), "Saved ✓")}>Save</button>
          </div>
        </>)}
        {tab === "password" && (<>
          <label>Current password</label><input type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" />
          <label>New password</label><input type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} placeholder="At least 8 characters" autoComplete="new-password" />
          <button className="btn primary block" disabled={!pw.current || !pw.next}
            onClick={() => run(() => api.updateMe({ current_password: pw.current, new_password: pw.next }), "Password changed ✓")}>Change password</button>
        </>)}
        {tab === "danger" && (<>
          <p className="muted">This permanently deletes your account, all your modules, uploaded material and progress. It can't be undone.</p>
          <label>Type your password to confirm</label><input type="password" value={del} onChange={(e) => setDel(e.target.value)} />
          <button className="btn danger block" disabled={!del} onClick={async () => {
            if (!confirm("Delete your account and everything in it?")) return;
            try { await api.deleteAccount(del); location.hash = ""; location.reload(); } catch (e) { setMsg({ ok: false, text: e.message }); }
          }}>Delete my account</button>
        </>)}
        {msg && <div className={msg.ok ? "ok-text" : "error-text"} style={{ marginTop: 10 }}>{msg.text}</div>}
        <p className="muted small" style={{ marginTop: 14 }}>Storage: {session.storage === "postgres" ? "Postgres" : "SQLite"} · AI: {session.ai_ready ? session.provider : "not set"}</p>
      </div>
    </div>
  );
}
