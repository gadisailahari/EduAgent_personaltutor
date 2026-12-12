// Study planner UI: four quick questions, the planner agent's recommendation, and the plan card on a module.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { navigate } from "../router.js";
import { prettyTopic } from "../topic.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const at9 = (days) => { const d = new Date(); d.setDate(d.getDate() + days); d.setHours(9, 0, 0, 0); return d.toISOString(); };

const Q = {
  level: [["beginner", "New to it", "I'm starting from scratch", "signal-low"], ["intermediate", "Some basics", "I know parts of it", "signal-medium"], ["advanced", "Confident", "I mostly know it", "signal-high"]],
  deadline: [["tomorrow", "Tomorrow", null, "alarm-clock"], ["week", "This week", null, "calendar"], ["two_weeks", "In 2 weeks", null, "calendar-days"], ["month", "This month", null, "calendar-range"], ["none", "No deadline", null, "infinity"]],
  minutes: [[15, "15 min"], [30, "30 min"], [60, "1 hour"], [120, "2+ hours"]],
  minutesIcon: "timer",
  goal: [["pass", "Just pass", "Get through the exam", "circle-check"], ["top", "Top grade", "Aim for the best mark", "trophy"], ["deep", "Deep understanding", "Really get it", "brain"]],
};
const DEADLINE_DAYS = { tomorrow: 1, week: 6, two_weeks: 14, month: 30 };

export function toAnswers(a) {
  return { level: a.level, goal: a.goal, minutes: a.minutes,
    deadline: a.deadline === "date" ? (a.date ? new Date(a.date + "T09:00").toISOString() : null)
      : a.deadline in DEADLINE_DAYS ? at9(DEADLINE_DAYS[a.deadline]) : null };
}

function Chips({ options, value, onChange }) {
  return (
    <div className="chips">
      {options.map(([v, label, sub, icon]) => (
        <button type="button" key={v} className={`chip ${value === v ? "on" : ""}`} aria-pressed={value === v} onClick={() => onChange(v)}>
          <b>{icon && <Icon name={icon} size={16} />}{label}</b>{sub && <small>{sub}</small>}
        </button>
      ))}
    </div>
  );
}

export function PlanQuestions({ value, onChange }) {
  const set = (k) => (v) => onChange({ ...value, [k]: v });
  return (
    <div className="plan-q">
      <label>How well do you know it?</label><Chips options={Q.level} value={value.level} onChange={set("level")} />
      <label>When is your exam or deadline?</label>
      <Chips options={[...Q.deadline, ["date", "Pick a date", null, "pin"]]} value={value.deadline} onChange={set("deadline")} />
      {value.deadline === "date" && <input type="date" min={today()} value={value.date || ""} onChange={(e) => set("date")(e.target.value)} style={{ maxWidth: 220 }} />}
      <label>How much time a day?</label><Chips options={Q.minutes.map(([v, l]) => [v, l, null, "timer"])} value={value.minutes} onChange={set("minutes")} />
      <label>What's your goal?</label><Chips options={Q.goal} value={value.goal} onChange={set("goal")} />
    </div>
  );
}

export const DEFAULT_ANSWERS = { level: "beginner", deadline: "none", minutes: 30, goal: "pass" };

// The planner's recommendation, with overrides for teacher and lesson depth.
export function PlanResult({ plan, modes, teachers, mode, setMode, teacher, setTeacher }) {
  const best = plan.best_teacher_info, assigned = teachers.find((t) => t.id === teacher) || plan.teacher_info;
  return (
    <div className="plan-result">
      <div className="pr-teacher">
        <TeacherAvatar id={assigned?.id || teacher} size="xl" aiTag />
        <div>
          <span className="eyebrow">{teacher === plan.best_teacher ? "Your best match" : "Your teacher"}</span>
          <h3>{assigned?.name} <span className="muted small">· {assigned?.tagline}</span></h3>
          <p>{plan.reasons[0]}</p>
          {plan.teacher_note && teacher !== plan.best_teacher && <p className="small hint"><Icon name="crown" size={14} /> {plan.teacher_note}</p>}
        </div>
      </div>
      <label>Lesson depth <span className="muted small">(sets how long each lesson is, and how many AI tokens it uses)</span></label>
      <div className="chips modes">
        {Object.entries(modes).map(([k, m]) => (
          <button type="button" key={k} className={`chip ${mode === k ? "on" : ""}`} aria-pressed={mode === k} onClick={() => setMode(k)}>
            <b>{m.name}{k === plan.mode && <span className="rec"> · recommended</span>}</b><small>{m.blurb} · ~{m.minutes} min</small>
          </button>
        ))}
      </div>
      {plan.reasons.slice(1).map((r) => <p key={r} className="small muted">• {r}</p>)}
      {!!plan.schedule.length && (<>
        <label>Your schedule</label>
        <div className="sched">
          {plan.schedule.slice(0, 7).map((e) => (
            <div key={e.date} className={`sched-day ${e.kind}`}>
              <b>{new Date(e.date + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</b>
              <span>{e.topics.map(prettyTopic).join(" · ")}</span>
            </div>
          ))}
          {plan.schedule.length > 7 && <p className="muted small">…and {plan.schedule.length - 7} more days</p>}
          {!!plan.overflow.length && <p className="small muted">If time allows: {plan.overflow.map(prettyTopic).join(", ")}</p>}
        </div>
      </>)}
      {!plan.schedule.length && <p className="muted small">Add topics to your roadmap and I'll turn them into a day-by-day schedule.</p>}
      <p className={`budget ${plan.budget.fits ? "" : "warn"}`}><Icon name="battery-medium" size={16} /> {plan.budget.text}</p>
      <details className="pick-teacher"><summary>Choose a different teacher</summary>
        <div className="teacher-mini">
          {teachers.map((t) => (
            <button type="button" key={t.id} disabled={t.locked} className={`chip ${teacher === t.id ? "on" : ""}`} onClick={() => setTeacher(t.id)}>
              <b><TeacherAvatar id={t.id} size="sm" /> {t.name}</b><small>{t.locked ? <><Icon name="lock" size={12} /> {t.plan_needed}</> : t.tagline}</small>
            </button>
          ))}
        </div>
      </details>
    </div>
  );
}

// Questions + live recommendation, used in the wizard and when changing a module's plan.
export function PlanBuilder({ moduleId, teachers, initial, onSave, saveLabel = "Save my plan", onCancel }) {
  const [answers, setAnswers] = useState(initial || DEFAULT_ANSWERS);
  const [res, setRes] = useState(null);
  const [mode, setMode] = useState(null);
  const [teacher, setTeacher] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => api.plannerPreview(toAnswers(answers), moduleId, today()).then((r) => {
      if (!alive) return;
      setRes(r); setMode(r.plan.mode); setTeacher(r.plan.teacher);
    }).catch((e) => setErr(e.message)), 150);
    return () => { alive = false; clearTimeout(t); };
  }, [JSON.stringify(answers), moduleId]);
  const save = async () => {
    setBusy(true); setErr("");
    try { await onSave({ answers: toAnswers(answers), today: today(), mode, teacher }); }
    catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <div className="plan-builder">
      <PlanQuestions value={answers} onChange={setAnswers} />
      <div className="pb-result">
        {res ? <PlanResult plan={res.plan} modes={res.modes} teachers={teachers} mode={mode} setMode={setMode} teacher={teacher} setTeacher={setTeacher} />
          : <div className="status"><span className="spinner" /> Planning…</div>}
      </div>
      {err && <div className="error-text">{err}</div>}
      <div className="row between">
        {onCancel ? <button className="btn ghost" onClick={onCancel}>Cancel</button> : <span />}
        <button className="btn primary" disabled={!res || busy} onClick={save}>{busy ? "Saving…" : saveLabel}</button>
      </div>
    </div>
  );
}

const countdown = (iso) => {
  if (!iso) return null;
  const h = (new Date(iso) - Date.now()) / 3.6e6;
  if (h <= 0) return "deadline passed";
  return h < 48 ? `${Math.round(h)} hours to go` : `${Math.round(h / 24)} days to go`;
};

// The card on a module's Learn tab.
export function PlanCard({ mod, teachers, onChanged }) {
  const [editing, setEditing] = useState(false);
  const p = mod.plan;
  if (editing || !p) {
    if (!editing) return (
      <div className="card plan-card-cta">
        <div><b className="row"><Icon name="route" size={17} /> Get a personal study plan</b><p className="muted small">Answer four quick questions and I'll pick the best teacher, lesson depth and a day-by-day schedule for you.</p></div>
        <button className="btn primary sm" onClick={() => setEditing(true)}>Plan it for me</button>
      </div>
    );
    const a = p?.answers;
    const initial = a ? { level: a.level, goal: a.goal, minutes: a.minutes, deadline: a.deadline ? "date" : "none", date: a.deadline ? a.deadline.slice(0, 10) : "" } : undefined;
    return (
      <div className="card"><h3 className="row" style={{ marginTop: 0 }}><Icon name="route" size={20} /> Your study plan</h3>
        <PlanBuilder moduleId={mod.id} teachers={teachers} initial={initial} onCancel={() => setEditing(false)}
          onSave={async (body) => { const r = await api.savePlan(mod.id, body); onChanged(r.module); setEditing(false); }} />
      </div>
    );
  }
  const t = p.teacher_info || {};
  const tip = async (id, action) => { const r = await api.planTip(mod.id, id, action); onChanged(r.module); };
  const todayTopics = p.today?.date === p.today_date ? p.today.topics : null;
  return (
    <div className="card plan-card">
      <div className="pc-head">
        <TeacherAvatar id={p.teacher} />
        <div>
          <b>{t.name} · {p.mode_info?.name} lessons</b>
          <span className="muted small">{countdown(p.answers.deadline) || "No deadline"} · {p.answers.minutes} min a day · goal: {{ pass: "pass", top: "top grade", deep: "deep understanding" }[p.answers.goal]}</span>
        </div>
        <button className="btn ghost sm" onClick={() => setEditing(true)}>Change plan</button>
      </div>
      {p.tips.map((x) => (
        <div key={x.id} className="coach-tip">
          <span><Icon name="compass" size={16} /> <b>Coach:</b> {x.text}</span>
          <span className="row"><button className="btn primary sm" onClick={() => tip(x.id, "apply")}>Apply</button><button className="btn ghost sm" onClick={() => tip(x.id, "dismiss")}>Not now</button></span>
        </div>
      ))}
      {p.today && (
        <div className="pc-today">
          <span className="eyebrow">{todayTopics ? "Today" : `Next: ${new Date(p.today.date + "T12:00").toLocaleDateString(undefined, { weekday: "long" })}`}</span>
          <div className="pc-topics">
            {p.today.topics.map((tp) => p.today.kind === "review"
              ? <button key={tp} className="btn sm" onClick={() => navigate(`/m/${mod.id}/quiz`, { topic: (mod.weak[0] || mod.topics_list[0]?.topic || "") })}><Icon name="clipboard-check" size={14} /> {tp}</button>
              : <span key={tp} className="pc-topic">{prettyTopic(tp)}
                  <button className="btn primary sm" onClick={() => navigate(`/m/${mod.id}/lesson`, { topic: tp })}><Icon name="play" size={14} /> Learn</button>
                  <button className="btn ghost sm" onClick={() => navigate(`/m/${mod.id}/quiz`, { topic: tp })}>Quiz</button></span>)}
          </div>
        </div>
      )}
    </div>
  );
}
