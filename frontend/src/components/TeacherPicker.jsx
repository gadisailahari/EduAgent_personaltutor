export default function TeacherPicker({ teachers, value, onChange }) {
  return (
    <div className="teacher-pick">
      {teachers.map((t) => (
        <button type="button" key={t.id} className={`tpick ${value === t.id ? "on" : ""}`} onClick={() => onChange(t.id)}>
          <span className="avatar">{t.emoji}</span>
          <span><b>{t.name}</b><small>{t.tagline}</small></span>
        </button>
      ))}
    </div>
  );
}
