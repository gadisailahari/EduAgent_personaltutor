import { Icon, TeacherAvatar, Logo } from "../icons.jsx";
// Shows how much of this month's AI allowance is used.
export function fmtDate(iso) {
  try { return new Date(iso + "T00:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }); } catch { return iso; }
}

export default function UsageMeter({ usage, compact = false }) {
  if (!usage) return null;
  if (usage.ai === false) return (
    <div className={`usage ${compact ? "compact" : ""}`}>
      <div className="usage-top">
        <span><b>Free plan</b> · {usage.trial_left > 0 ? <><Icon name="sparkles" size={14} /> <b>{usage.trial_left}</b> free AI lesson{usage.trial_left === 1 ? "" : "s"} with Mia left, then </> : ""}lessons and quizzes from your own documents</span>
        <a href="#/plans"><Icon name="crown" size={14} /> Get AI teachers</a>
      </div>
    </div>
  );
  const unlimited = usage.limit_usd == null;
  const pct = unlimited ? 0 : usage.percent;
  const tone = pct >= 100 ? "full" : pct >= 80 ? "high" : "";
  return (
    <div className={`usage ${compact ? "compact" : ""} ${tone}`}>
      <div className="usage-top">
        <span><b>AI allowance</b> · {usage.plan_name}</span>
        <span className="muted">
          {unlimited ? `$${usage.spent_usd.toFixed(2)} used this month`
            : pct >= 100 ? `Used up · resets ${fmtDate(usage.resets_on)}`
            : `${pct}% used · ≈ ${usage.lessons_left} lesson${usage.lessons_left === 1 ? "" : "s"} left · resets ${fmtDate(usage.resets_on)}`}
        </span>
      </div>
      {!unlimited && <div className="usage-bar"><div style={{ width: `${Math.max(2, pct)}%` }} /></div>}
      {!compact && (
        <div className="usage-counts muted small">
          This month: {usage.this_month.lesson || 0} lessons · {usage.this_month.quiz || 0} quizzes · {usage.this_month.chat || 0} chats
          {(usage.this_month.photo || 0) > 0 && ` · ${usage.this_month.photo} photos`}
        </div>
      )}
    </div>
  );
}
