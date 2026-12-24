// Admin only: everyone's usage this month, and plan changes.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

export default function AdminPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = () => api.adminUsers().then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (error) return <div className="page"><div className="status bad">{error}</div></div>;
  if (!data) return <div className="page"><div className="status"><span className="spinner" /> Loading…</div></div>;
  const capPct = Math.min(100, Math.round((data.today_spend / data.daily_budget) * 100));

  return (
    <div className="page">
      <div className="page-head"><div><h1>Admin</h1><p className="muted">Users, plans and AI spend</p></div></div>
      <div className="admin-stats">
        <div className="card stat"><span className="muted small">Users</span><b>{data.users.length}</b></div>
        <div className="card stat"><span className="muted small">AI spend this month</span><b>${data.month_spend.toFixed(2)}</b></div>
        <div className="card stat"><span className="muted small">Today vs daily cap</span><b>${data.today_spend.toFixed(2)} <small className="muted">/ ${data.daily_budget}</small></b>
          <div className="usage-bar"><div style={{ width: `${Math.max(2, capPct)}%` }} /></div></div>
        <div className="card stat"><span className="muted small">Sign-ups</span><b>{{ open: "Open", code: "Invite code", closed: "Closed" }[data.signup]}</b></div>
      </div>
      <div className="admin-two">
        <div className="card">
          <h3 className="row" style={{ marginTop: 0 }}><Icon name="trending-up" size={18} /> Funnel (students)</h3>
          {[["Signed up", "signed_up"], ["Confirmed email", "verified"], ["Made a module", "made_module"], ["Took a lesson", "took_lesson"],
            ["Took a quiz", "took_quiz"], ["Asked to upgrade", "asked_upgrade"], ["Paying", "paying"]].map(([label, k]) => {
            const n = data.funnel[k], top = data.funnel.signed_up || 1;
            return <div key={k} className="funnel-row"><span>{label}</span><div className="usage-bar"><div style={{ width: `${Math.max(2, Math.round(n / top * 100))}%` }} /></div><b>{n}</b></div>;
          })}
          <p className="muted small">{data.funnel.referred} joined through a friend's link.</p>
        </div>
        <div className="card">
          <h3 className="row" style={{ marginTop: 0 }}><Icon name="plug" size={18} /> Setup</h3>
          {[["Emails (Resend)", data.keys.email, "RESEND_API_KEY"], ["Online payments (Lemon Squeezy)", data.keys.payments, "LEMONSQUEEZY_*"],
            ["Error alerts (Sentry)", data.keys.sentry, "SENTRY_DSN"], ["Analytics (Plausible)", data.keys.analytics, "PLAUSIBLE_DOMAIN"],
            ["Own domain", !!data.keys.public_url, "PUBLIC_URL"]].map(([label, on, v]) =>
            <div key={label} className="setup-row"><span className="row"><Icon name={on ? "circle-check" : "circle"} size={16} className={on ? "ok-text" : "muted"} /> {label}</span><code className="small">{on ? "on" : v}</code></div>)}
        </div>
      </div>
      {data.feedback.some((f) => !f.done) && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3 className="row" style={{ marginTop: 0 }}><Icon name="message-square" size={18} /> Feedback</h3>
          {data.feedback.filter((f) => !f.done).map((f) => (
            <div key={f.id} className="req-row">
              <div><b>{f.name || "?"}</b> <span className="muted small">{f.email} · {(f.created_at || "").slice(0, 16).replace("T", " ")}</span><br />{f.message}</div>
              <button className="btn ghost sm" onClick={async () => { await api.adminFeedback(f.id, true); load(); }}><Icon name="check" size={14} /> Done</button>
            </div>
          ))}
        </div>
      )}
      {data.requests.length > 0 && (
        <div className="card" style={{ marginTop: 16, borderColor: "var(--yellow)" }}>
          <h3 className="row" style={{ marginTop: 0 }}><Icon name="hourglass" size={18} /> Plan requests ({data.requests.length})</h3>
          <p className="muted small" style={{ marginTop: -6 }}>Check the payment arrived, then activate. The student's plan changes immediately.</p>
          {data.requests.map((r) => (
            <div key={r.id} className="req-row">
              <div>
                <b>{r.user?.name}</b> <span className="muted small">{r.user?.email}</span><br />
                <span className="small">{data.plans[r.user?.plan]?.name || r.user?.plan} → <b>{data.plans[r.plan]?.name || r.plan}</b> ({r.period})</span>
                {r.note && <span className="small muted"> · “{r.note}”</span>}
                <span className="small muted"> · {(r.created_at || "").slice(0, 16).replace("T", " ")}</span>
              </div>
              <div className="row">
                <button className="btn primary sm" onClick={async () => { await api.adminRequest(r.id, "activate"); load(); }}><Icon name="check" size={14} /> Activate</button>
                <button className="btn ghost sm" onClick={async () => { await api.adminRequest(r.id, "dismiss"); load(); }}>Dismiss</button>
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="card" style={{ marginTop: 16, overflowX: "auto" }}>
        <table className="admin-table">
          <thead><tr><th>User</th><th>Plan</th><th>This month</th><th>Lessons</th><th>Quizzes</th><th>Chats</th><th>Modules</th><th>Joined</th></tr></thead>
          <tbody>
            {data.users.map((u) => {
              const pct = u.allowance ? Math.min(100, Math.round((u.month_cost / u.allowance) * 100)) : null;
              return (
                <tr key={u.user_id}>
                  <td><b>{u.name}</b>{u.is_admin && <span className="pill" style={{ marginLeft: 6 }}>admin</span>}<br /><span className="muted small">{u.email}</span></td>
                  <td>{u.is_admin ? <span className="muted">unlimited</span> : (
                    <select className="sm" value={u.plan} onChange={async (e) => { await api.adminSetPlan(u.user_id, e.target.value); load(); }}>
                      {Object.entries(data.plans).map(([k, p]) => <option key={k} value={k}>{p.name}{p.price ? ` · ${p.price}` : ""}</option>)}
                    </select>)}</td>
                  <td>${u.month_cost.toFixed(3)}{pct != null && <div className="usage-bar thin"><div style={{ width: `${Math.max(2, pct)}%` }} /></div>}</td>
                  <td>{u.lessons}</td><td>{u.quizzes}</td><td>{u.chats}</td><td>{u.modules}</td>
                  <td className="muted small">{(u.created_at || "").slice(0, 10)}{!u.is_admin && <><br /><a href="#" onClick={async (e) => {
                    e.preventDefault(); const r = await api.adminResetLink(u.user_id);
                    try { await navigator.clipboard.writeText(r.link); alert(`Reset link copied (works for ${r.expires_hours} hours). Send it to ${u.email}.`); }
                    catch { prompt("Send this reset link to the student:", r.link); }
                  }}><Icon name="key-round" size={13} /> reset link</a></>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {data.audit?.length > 0 && (
        <div className="card" style={{ marginTop: 16, overflowX: "auto" }}>
          <h3 className="row" style={{ marginTop: 0 }}><Icon name="shield-check" size={18} /> Admin activity</h3>
          <table className="admin-table">
            <thead><tr><th>When</th><th>Admin</th><th>Action</th><th>Target</th><th>Details</th><th>From</th></tr></thead>
            <tbody>
              {data.audit.map((a, i) => (
                <tr key={i}>
                  <td className="muted small">{new Date(a.at).toLocaleString()}</td><td>{a.admin}</td>
                  <td>{a.action.replaceAll("_", " ")}</td><td className="muted small">{a.target}</td>
                  <td className="muted small">{Object.entries(a.detail || {}).map(([k, v]) => `${k}: ${v}`).join(" · ")}</td>
                  <td className="muted small">{a.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small" style={{ marginTop: 12 }}>Free uses no AI. AI allowances and prices are Railway variables: PLAN_PLUS_USD, PLAN_PRO_USD, PLAN_PREMIUM_USD, PRICE_PLUS, PRICE_PRO, PRICE_PREMIUM, DAILY_BUDGET_USD. Payment instructions shown to students: PAYMENT_INSTRUCTIONS, PAYMENT_LINK.</p>
    </div>
  );
}
