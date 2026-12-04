// Admin only: everyone's usage this month, and plan changes.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { href } from "../router.js";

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
      <a className="crumb" href={href("/app")}>← My modules</a>
      <div className="page-head"><div><h1>Admin</h1><p className="muted">Users, plans and AI spend</p></div></div>
      <div className="admin-stats">
        <div className="card stat"><span className="muted small">Users</span><b>{data.users.length}</b></div>
        <div className="card stat"><span className="muted small">AI spend this month</span><b>${data.month_spend.toFixed(2)}</b></div>
        <div className="card stat"><span className="muted small">Today vs daily cap</span><b>${data.today_spend.toFixed(2)} <small className="muted">/ ${data.daily_budget}</small></b>
          <div className="usage-bar"><div style={{ width: `${Math.max(2, capPct)}%` }} /></div></div>
        <div className="card stat"><span className="muted small">Sign-ups</span><b>{{ open: "Open", code: "Invite code", closed: "Closed" }[data.signup]}</b></div>
      </div>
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
                      {Object.entries(data.plans).map(([k, p]) => <option key={k} value={k}>{p.name}{p.monthly_usd != null ? ` ($${p.monthly_usd}/mo)` : ""}</option>)}
                    </select>)}</td>
                  <td>${u.month_cost.toFixed(3)}{pct != null && <div className="usage-bar thin"><div style={{ width: `${Math.max(2, pct)}%` }} /></div>}</td>
                  <td>{u.lessons}</td><td>{u.quizzes}</td><td>{u.chats}</td><td>{u.modules}</td>
                  <td className="muted small">{(u.created_at || "").slice(0, 10)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted small" style={{ marginTop: 12 }}>Allowances and the daily cap are set with Railway variables: PLAN_FREE_USD, PLAN_PRO_USD, DAILY_BUDGET_USD.</p>
    </div>
  );
}
