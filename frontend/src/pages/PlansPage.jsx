// Plans: Free / Plus / Pro / Premium. "Subscribe" sends a request that the admin activates.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const ALL_TEACHERS = ["mia", "ada", "socrates", "max", "kai"];

export default function PlansPage({ onChanged, paid }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [pick, setPick] = useState(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [teachers, setTeachers] = useState({});
  const [period, setPeriod] = useState("monthly");
  const load = () => api.plans().then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    if (paid) { const t = setInterval(() => { load(); onChanged?.(); }, 4000); setTimeout(() => clearInterval(t), 40000); return () => clearInterval(t); }
    api.teachers().then((r) => setTeachers(Object.fromEntries(r.teachers.map((t) => [t.id, t])))).catch(() => {});
  }, []);

  if (error) return <div className="page"><div className="status bad">{error}</div></div>;
  if (!data) return <div className="page"><div className="status"><span className="spinner" /> Loading…</div></div>;
  const planName = (id) => data.plans.find((p) => p.id === id)?.name || id;
  const order = data.plans.map((p) => p.id);

  const online = (id) => data.payment.online?.[`${id}:${period}`];
  const choose = async (p) => {
    if (p.id !== "free" && online(p.id)) {
      setBusy(true);
      try { window.location.href = (await api.checkout(p.id, period)).url; } catch (e) { alert(e.message); setBusy(false); }
    } else setPick(p);
  };
  const send = async () => {
    setBusy(true);
    try { await api.requestPlan(pick.id, note, period); setPick(null); setNote(""); await load(); onChanged?.(); }
    catch (e) { alert(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="page">
      <div className="center" style={{ marginBottom: 22 }}>
        <h1>Choose your plan</h1>
        <p className="muted">Start free with your own documents. Upgrade for AI teachers who explain, answer questions and teach any topic.</p>
      </div>

      <div className="period-toggle">
        <button className={period === "monthly" ? "on" : ""} onClick={() => setPeriod("monthly")}>Monthly</button>
        <button className={period === "yearly" ? "on" : ""} onClick={() => setPeriod("yearly")}>Yearly <span className="save-tag">2 months free</span></button>
      </div>
      {paid && <div className="pending-banner"><span><Icon name="party-popper" size={16} /> Thanks for subscribing! Your plan switches on within a minute. This page updates by itself.</span></div>}
      {data.payment.portal && <p className="center small"><a href={data.payment.portal} target="_blank" rel="noreferrer">Manage billing, invoices or cancel <Icon name="arrow-up-right" size={14} /></a></p>}
      {data.pending && (
        <div className="pending-banner">
          <span><Icon name="hourglass" size={15} /> You asked for <b>{planName(data.pending.plan)}</b>. It will switch on as soon as the admin confirms your payment.</span>
          <button className="btn ghost sm" onClick={async () => { await api.cancelPlanRequest(); load(); onChanged?.(); }}>Cancel request</button>
        </div>
      )}

      <div className="plan-grid">
        {data.plans.map((p) => {
          const current = p.id === data.current;
          const up = order.indexOf(p.id) > order.indexOf(data.current);
          return (
            <div key={p.id} className={`card plan-card ${current ? "current" : ""} ${p.id === "pro" ? "featured" : ""}`}>
              {p.id === "pro" && <span className="plan-badge">Most popular</span>}
              <h3>{p.name}</h3>
              <div className="price">{period === "yearly" && p.id !== "free" ? p.price_yearly : p.price}<span>{p.id === "free" ? "" : period === "yearly" ? " /year" : " /month"}</span></div>
              <p className="muted small">{p.blurb}</p>
              <div className="tline" title="Teachers included">
                {(p.teachers === null ? ALL_TEACHERS : p.teachers.length ? p.teachers : ["notes"]).map((id) => <TeacherAvatar key={id} id={id} size="sm" />)}
              </div>
              <p className="small" style={{ margin: 0 }}>{p.ai ? <>≈ <b>{p.lessons}</b> AI lessons a month</> : <>Unlimited lessons from your notes</>}</p>
              <ul>{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
              {data.is_admin ? <button className="btn block" disabled>Admins are unlimited</button>
                : current ? <button className="btn block" disabled><Icon name="check" size={15} /> Your plan</button>
                : data.pending?.plan === p.id ? <button className="btn block" disabled><Icon name="hourglass" size={15} /> Requested</button>
                : <button className={`btn block ${up ? "primary" : "ghost"}`} disabled={busy} onClick={() => choose(p)}>{up ? `Subscribe to ${p.name}` : `Switch to ${p.name}`}</button>}
            </div>
          );
        })}
      </div>
      <p className="muted small center" style={{ marginTop: 18 }}>Plans renew automatically until you cancel. You keep all your notes and progress when you change plan. <a href="#/refunds">Refund policy</a></p>

      {pick && (
        <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && setPick(null)}>
          <div className="modal card">
            <div className="row between"><h2 style={{ margin: 0 }}>{pick.id === "free" ? "Switch to Free" : `Subscribe to ${pick.name}`}</h2>
              <button className="icon-btn" aria-label="Close" onClick={() => setPick(null)}><Icon name="x" /></button></div>
            {pick.id !== "free" && <p className="price-line"><b style={{ fontSize: "1.6rem" }}>{period === "yearly" ? pick.price_yearly : pick.price}</b> <span className="muted">/ {period === "yearly" ? "year" : "month"}</span></p>}
            {pick.id !== "free" && (data.payment.instructions || data.payment.link
              ? <div className="card" style={{ background: "rgba(0,0,0,.18)" }}>
                  <b>How to pay</b>
                  {data.payment.instructions && <p style={{ margin: "6px 0" }}>{data.payment.instructions}</p>}
                  {data.payment.link && <a className="btn sm" href={data.payment.link} target="_blank" rel="noreferrer">Open payment page <Icon name="arrow-up-right" size={14} /></a>}
                </div>
              : <p className="muted">Send your request and the admin will contact you about payment.</p>)}
            <label>{pick.id === "free" ? "Anything to tell the admin? (optional)" : "Payment reference or message (optional)"}</label>
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={pick.id === "free" ? "" : "e.g. transaction ID"} />
            <p className="muted small">Your plan switches on as soon as the admin confirms. You'll see it here and on your dashboard.</p>
            <button className="btn primary block" disabled={busy} onClick={send}>{busy ? "Sending…" : "Send request"}</button>
          </div>
        </div>
      )}
    </div>
  );
}
