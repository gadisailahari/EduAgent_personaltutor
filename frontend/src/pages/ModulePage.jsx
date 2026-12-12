import { prettyTopic } from "../topic.js";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { navigate, href } from "../router.js";
import { Ring } from "./Dashboard.jsx";
import NotesPanel from "../components/NotesPanel.jsx";
import ChatPanel from "../components/ChatPanel.jsx";
import TeacherPicker from "../components/TeacherPicker.jsx";
import { useTrialPref } from "./LessonPage.jsx";
import { PlanCard } from "../components/StudyPlan.jsx";
import Rich from "../components/Rich.jsx";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const TABS = [["learn", "Learn", "presentation"], ["material", "Material", "library"], ["chat", "Chat", "message-square"], ["roadmap", "Roadmap", "map"], ["settings", "Settings", "settings"]];
const STATUS = { passed: ["circle-check", "Passed"], review: ["alert", "Review"], next: ["arrow-right", "Up next"], todo: ["circle", ""] };

export default function ModulePage({ id, tab = "learn", session, teachers }) {
  const [mod, setMod] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { setMod(null); api.module(id).then((r) => setMod(r.module)).catch((e) => setError(e.message)); }, [id]);
  if (error) return <div className="page"><div className="status bad">{error}</div><a href={href("/app")}><Icon name="arrow-left" size={14} /> Back</a></div>;
  if (!mod) return <div className="page"><div className="status"><span className="spinner" /> Loading…</div></div>;

  return (
    <div className="page">
      <div className="mod-head">
        <a className="crumb" href={href("/app")}><Icon name="arrow-left" size={14} /> My modules</a>
        <div className="row between wrap">
          <div className="row">
            <TeacherAvatar id={session.user.ai ? mod.teacher.id : "notes"} size="xl" aiTag />
            <div><h1>{mod.name}</h1><p className="muted">{session.user.ai ? <>with <b>{mod.teacher.name}</b></> : <>taught from <b>your documents</b></>}{mod.description ? ` · ${mod.description}` : ""}</p></div>
          </div>
          <div className="row"><Ring pct={mod.completion} size={58} /><span className="muted small">{mod.topics_list.filter((t) => t.status === "passed").length}/{mod.topics} topics passed</span></div>
        </div>
        <div className="tabs">
          {TABS.map(([k, label, icon]) => <a key={k} className={tab === k ? "on" : ""} href={href(`/m/${id}/${k}`)}><Icon name={icon} size={16} /> {label}</a>)}
        </div>
      </div>
      {tab === "learn" && <Learn mod={mod} session={session} teachers={teachers} onChanged={setMod} />}
      {tab === "material" && <NotesPanel module={mod} onChanged={setMod} />}
      {tab === "chat" && (session.user.ai ? <ChatPanel module={mod} onChanged={setMod} /> : <Locked what="Chatting with a teacher" />)}
      {tab === "roadmap" && <Roadmap mod={mod} onChanged={setMod} aiReady={session.ai_ready} ai={session.user.ai} />}
      {tab === "settings" && <Settings mod={mod} teachers={teachers} onChanged={setMod} />}
    </div>
  );
}

function Learn({ mod, session, teachers, onChanged }) {
  const [ask, setAsk] = useState("");
  const [report, setReport] = useState(""); const [rBusy, setRBusy] = useState(false);
  const lesson = (topic, q) => navigate(`/m/${mod.id}/lesson`, { topic, q });
  const quiz = (topic) => navigate(`/m/${mod.id}/quiz`, { topic });
  const next = mod.topics_list.find((t) => t.status === "next");

  return (
    <div className="learn">
      <PlanCard mod={mod} teachers={teachers} onChanged={onChanged} />
      <form className="card teach-any" onSubmit={(e) => { e.preventDefault(); ask.trim() && lesson("", ask.trim()); }}>
        <label className="row"><Icon name={session.user.ai ? "presentation" : "file-text"} size={16} /> {session.user.ai ? "Teach me anything: a topic, a question, or paste a homework problem" : "Teach me a part of my notes: type a topic from your documents"}</label>
        {!session.user.ai && session.user.usage?.trial_left > 0 && <TrialToggle left={session.user.usage.trial_left} verify={session.user.usage.needs_verify} />}
        {!session.user.ai && !mod.notes_list.length && !(session.user.usage?.trial_left > 0) && <p className="muted small">The Free plan teaches from your own documents. <a href={href(`/m/${mod.id}/material`)}>Add your notes first</a>, or <a href={href("/plans")}>upgrade</a> for AI teachers who can teach any topic.</p>}
        <div className="row">
          <input value={ask} onChange={(e) => setAsk(e.target.value)} placeholder={`e.g. "${mod.next_topic ? prettyTopic(mod.next_topic) : "the main idea of chapter 2"}" or "solve 2x + 3 = 11"`} />
          <button className="btn primary" disabled={!ask.trim() || !session.ai_ready}>Start lesson</button>
        </div>
      </form>

      {next && (
        <div className="card upnext">
          <div><span className="eyebrow">Up next</span><h2>{prettyTopic(next.topic)}</h2>
            {!!next.prerequisites.length && <p className="muted">Builds on: {next.prerequisites.map(prettyTopic).join(", ")}</p>}</div>
          <div className="row wrap">
            <button className="btn primary" disabled={!session.ai_ready} onClick={() => lesson(next.topic)}><Icon name="play" size={16} /> Start blackboard lesson</button>
            <button className="btn" disabled={!session.ai_ready} onClick={() => quiz(next.topic)}><Icon name="clipboard-check" size={16} /> Quiz me</button>
          </div>
        </div>
      )}

      <div className="learn-cols">
        <div className="card">
          <div className="row between"><h3>Roadmap</h3><a className="small" href={href(`/m/${mod.id}/roadmap`)}>Edit</a></div>
          {!mod.topics_list.length && <p className="muted">No topics yet. <a href={href(`/m/${mod.id}/roadmap`)}>Add or draft a roadmap</a>, or use "Teach me anything" above.</p>}
          <ol className="topic-list">
            {mod.topics_list.map((t) => (
              <li key={t.topic} className={t.status}>
                <span className={`t-icon st-${t.status}`}><Icon name={STATUS[t.status][0]} size={18} /></span>
                <span className="t-name">{prettyTopic(t.topic)}{STATUS[t.status][1] && <em>{STATUS[t.status][1]}</em>}</span>
                <span className="t-actions">
                  <button className="btn sm" disabled={!session.ai_ready} onClick={() => lesson(t.topic)}>Teach</button>
                  <button className="btn sm ghost" disabled={!session.ai_ready} onClick={() => quiz(t.topic)}>Quiz</button>
                </span>
              </li>
            ))}
          </ol>
        </div>
        <div className="side-col">
          <div className="card">
            <h3>Progress</h3>
            {mod.weak.length ? <p><Icon name="alert" size={15} /> Needs review: <b>{mod.weak.map(prettyTopic).join(", ")}</b></p> : <p className="muted">No weak topics yet.</p>}
            {!!mod.recent_quizzes.length && (
              <ul className="recent">{mod.recent_quizzes.map((q, i) => <li key={i}><span>{prettyTopic(q.topic)}</span><b>{q.score}/{q.total}</b></li>)}</ul>
            )}
            <button className="btn sm" disabled={rBusy || !session.ai_ready} onClick={async () => {
              setRBusy(true); try { setReport((await api.report(mod.id)).report); } catch (e) { setReport(e.message); } finally { setRBusy(false); }
            }}>{rBusy ? "Writing…" : session.user.ai ? <><Icon name="message-square" size={15} /> Note from {mod.teacher.name}</> : <><Icon name="chart-column" size={15} /> Progress summary</>}</button>
            {report && <div className="report"><Rich text={report} /></div>}
          </div>
          <div className="card">
            <h3>Material</h3>
            <p className="muted">{mod.notes_list.length ? `${mod.notes_list.length} item(s) from your notes` : "No notes yet. Lessons use general knowledge."}</p>
            <a className="btn sm" href={href(`/m/${mod.id}/material`)}>＋ Add material</a>
          </div>
        </div>
      </div>
    </div>
  );
}

function TrialToggle({ left, verify }) {
  const [on, setOn] = useState(useTrialPref());
  return (
    <label className="check trial-toggle">
      <input type="checkbox" checked={on} onChange={(e) => { setOn(e.target.checked); try { localStorage.setItem("eduagent_use_trial", e.target.checked ? "1" : "0"); } catch { /* ignore */ } }} />
      <span><Icon name="sparkles" size={14} /> Use my <b>{left} free AI lesson{left === 1 ? "" : "s"}</b> with Mia{verify ? " (confirm your email first)" : ""}. Untick to learn from your notes without AI and save them for later.</span>
    </label>
  );
}

function Locked({ what }) {
  return (
    <div className="card center-card locked-card">
      <div className="limit-ico"><Icon name="lock" size={36} strokeWidth={1.6} /></div>
      <h2>{what} is part of Plus, Pro and Premium</h2>
      <p className="muted">On the Free plan you learn from your own documents: lessons on the blackboard and quizzes made from your notes, with no AI.
        Upgrade to talk with an AI teacher, ask questions mid-lesson and learn any topic.</p>
      <a className="btn primary" href={href("/plans")}><Icon name="crown" size={15} /> See plans</a>
    </div>
  );
}

function Roadmap({ mod, onChanged, aiReady, ai }) {
  const [text, setText] = useState(mod.topics_text); const [busy, setBusy] = useState(""); const [msg, setMsg] = useState("");
  const run = async (label, fn) => { setBusy(label); setMsg(""); try { const r = await fn(); onChanged(r.module); setText(r.module.topics_text); setMsg("Saved"); } catch (e) { setMsg(e.message); } finally { setBusy(""); } };
  return (
    <div className="card">
      <h3>Roadmap</h3>
      <p className="muted">One topic per line, in study order. Prerequisites: <code>topic &lt;- earlier topic, another topic</code>. Your teacher recommends the next topic whose prerequisites you've passed.</p>
      <textarea rows={14} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row wrap">
        <button className="btn primary" disabled={!!busy} onClick={() => run("Saving…", () => api.saveTopics(mod.id, text))}>Save roadmap</button>
        <button className="btn" disabled={!!busy || (ai && !aiReady)} onClick={() => run(ai ? "Drafting from your material…" : "Reading your headings…", () => api.draftTopics(mod.id))}>{ai ? <><Icon name="sparkles" size={15} /> Redraft from my material</> : <><Icon name="list" size={15} /> Make topics from my notes' headings</>}</button>
        {busy && <span className="status"><span className="spinner" /> {busy}</span>}
        {msg && !busy && <span className="muted">{msg}</span>}
      </div>
    </div>
  );
}

function Settings({ mod, teachers, onChanged }) {
  const [name, setName] = useState(mod.name); const [goal, setGoal] = useState(mod.description);
  const [teacher, setTeacher] = useState(mod.teacher.id); const [msg, setMsg] = useState("");
  return (
    <div className="card">
      <h3>Module settings</h3>
      <label>Name</label><input value={name} onChange={(e) => setName(e.target.value)} />
      <label>Goal</label><input value={goal} onChange={(e) => setGoal(e.target.value)} />
      <label>Teacher</label><TeacherPicker teachers={teachers} value={teacher} onChange={setTeacher} />
      <div className="row">
        <button className="btn primary" onClick={async () => {
          try { const r = await api.updateModule(mod.id, { name, description: goal, teacher_id: teacher }); onChanged(r.module); setMsg("Saved"); }
          catch (e) { setMsg(e.message); }
        }}>Save</button>
        {msg && <span className="muted">{msg}</span>}
      </div>
      <hr />
      <h3 className="danger-title">Delete module</h3>
      <p className="muted">Removes the module, its roadmap and progress.</p>
      <button className="btn danger" onClick={async () => {
        if (!confirm(`Delete "${mod.name}" and all its progress?`)) return;
        await api.deleteModule(mod.id); navigate("/app");
      }}>Delete {mod.name}</button>
    </div>
  );
}
