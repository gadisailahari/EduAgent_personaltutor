export default function TeacherPicker({ teachers, value, onChange }) {
  return (
    <div className="teacher-pick">
      {teachers.map((t) => (
        <button type="button" key={t.id} className={`tpick ${value === t.id ? "on" : ""} ${t.locked ? "locked" : ""}`}
          onClick={() => { if (t.locked) { if (confirm(`${t.name} teaches on the ${t.plan_needed} plan and above. See plans?`)) window.location.hash = "/plans"; } else onChange(t.id); }}
          title={t.locked ? `${t.plan_needed} plan` : ""}>
          <span className="avatar">{t.emoji}</span>
          <span><b>{t.name}</b><small>{t.tagline}</small></span>
          {t.locked && <span className="lock-tag">🔒 {t.plan_needed}</span>}
        </button>
      ))}
    </div>
  );
}
