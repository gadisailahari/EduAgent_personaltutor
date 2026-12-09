import { prettyTopic } from "../topic.js";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { navigate, href } from "../router.js";
import TeacherPicker from "../components/TeacherPicker.jsx";
import NotesPanel from "../components/NotesPanel.jsx";
import UsageMeter from "../components/UsageMeter.jsx";

export default function Dashboard({ session, teachers }) {
  const [mods, setMods] = useState(null);
  const [error, setError] = useState("");
  const [wizard, setWizard] = useState(false);
  useEffect(() => { api.modules().then((r) => setMods(r.modules)).catch((e) => setError(e.message)); }, []);
  const name = session.user?.name?.split(" ")[0];

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Hi {name} 👋</h1><p className="muted">What are we learning today?</p></div>
        <button className="btn primary" onClick={() => setWizard(true)}>＋ New module</button>
      </div>
      <UsageMeter usage={session.user.usage} compact />
      {session.user.pending_request && <div className="pending-banner"><span>⏳ Your <b>{session.user.pending_request.plan}</b> request is waiting for the admin to confirm payment.</span><a className="btn ghost sm" href="#/plans">View</a></div>}
      {error && <div className="status bad">{error}</div>}
      {!mods && !error && <div className="status"><span className="spinner" /> Loading your modules…</div>}
      {mods && (
        <div className="mod-grid">
          {mods.map((m) => (
            <a key={m.id} className="card mod-card" href={href(`/m/${m.id}`)}>
              <div className="row between"><span className="avatar">{m.teacher.emoji}</span><Ring pct={m.completion} /></div>
              <h3>{m.name}</h3>
              <p className="muted clamp">{m.description || `with ${m.teacher.name}`}</p>
              <div className="mod-meta"><span>{m.topics} topics</span><span>{m.notes} notes</span></div>
              {m.next_topic && <div className="next">Next: <b>{prettyTopic(m.next_topic)}</b></div>}
            </a>
          ))}
          <button className="card mod-card add" onClick={() => setWizard(true)}>
            <span className="plus">＋</span><b>Add a module</b><span className="muted">Any subject: upload notes or just pick a topic</span>
          </button>
        </div>
      )}
      {wizard && <NewModuleWizard teachers={teachers} aiReady={session.ai_ready} onClose={() => setWizard(false)} />}
    </div>
  );
}

export function Ring({ pct = 0, size = 46 }) {
  const r = 18, c = 2 * Math.PI * r;
  return (
    <svg className="ring" width={size} height={size} viewBox="0 0 44 44">
      <circle cx="22" cy="22" r={r} className="ring-bg" />
      <circle cx="22" cy="22" r={r} className="ring-fg" strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} />
      <text x="22" y="26" textAnchor="middle">{pct}%</text>
    </svg>
  );
}

function NewModuleWizard({ teachers, aiReady, onClose }) {
  const [step, setStep] = useState(1);
  const [name, setName] = useState(""); const [goal, setGoal] = useState(""); const [teacher, setTeacher] = useState("mia");
  const [mod, setMod] = useState(null);
  const [topics, setTopics] = useState("");
  const [busy, setBusy] = useState(""); const [err, setErr] = useState("");

  async function create() {
    setBusy("Creating…"); setErr("");
    try { const r = await api.createModule({ name, description: goal, teacher_id: teacher }); setMod(r.module); setStep(2); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  }
  async function draft() {
    setBusy("Drafting a roadmap from your material…"); setErr("");
    try { const r = await api.draftTopics(mod.id); setMod(r.module); setTopics(r.module.topics_text); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  }
  async function finish() {
    setBusy("Saving…"); setErr("");
    try { if (topics.trim()) await api.saveTopics(mod.id, topics); navigate(`/m/${mod.id}`); }
    catch (e) { setErr(e.message); setBusy(""); }
  }

  return (
    <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && step === 1 && onClose()}>
      <div className="modal card wide">
        <div className="wizard-steps">
          {["Basics", "Material", "Roadmap"].map((s, i) => <span key={s} className={step === i + 1 ? "on" : step > i + 1 ? "done" : ""}>{i + 1}. {s}</span>)}
        </div>
        {step === 1 && (<>
          <h2>New module</h2>
          <label>What do you want to learn? *</label>
          <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Organic Chemistry, Calculus I, Spanish A2, NCLEX prep" />
          <label>Your goal (optional)</label>
          <input value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="e.g. Pass my final on Dec 15; focus on reaction mechanisms" />
          <label>Choose your teacher</label>
          <TeacherPicker teachers={teachers} value={teacher} onChange={setTeacher} />
          {err && <div className="error-text">{err}</div>}
          <div className="row between"><button className="btn ghost" onClick={onClose}>Cancel</button>
            <button className="btn primary" disabled={!name.trim() || !!busy} onClick={create}>{busy || "Next →"}</button></div>
        </>)}
        {step === 2 && mod && (<>
          <h2>Add your material <span className="muted small">(optional)</span></h2>
          <p className="muted">Lectures, slides, textbook chapters, photos of notes, homework, a YouTube lecture. Add as much as you like; you can add more later.</p>
          <NotesPanel compact module={mod} onChanged={setMod} />
          <div className="row between"><span />
            <button className="btn primary" onClick={() => { setStep(3); if (aiReady && !topics) draft(); }}>Next →</button></div>
        </>)}
        {step === 3 && mod && (<>
          <h2>Your roadmap</h2>
          <p className="muted">Topics in study order. Add prerequisites with <code>topic &lt;- earlier topic</code>.</p>
          <textarea rows={10} value={topics} onChange={(e) => setTopics(e.target.value)}
            placeholder={"One topic per line, e.g.\nalkanes\nalkenes <- alkanes\nreaction mechanisms <- alkanes, alkenes"} />
          {busy && <div className="status"><span className="spinner" /> {busy}</div>}
          {err && <div className="error-text">{err}</div>}
          <div className="row between">
            <button className="btn ghost" disabled={!aiReady || !!busy} onClick={draft}>✨ {topics ? "Redraft" : "Draft"} it for me</button>
            <button className="btn primary" disabled={!!busy} onClick={finish}>Start learning →</button>
          </div>
        </>)}
      </div>
    </div>
  );
}
