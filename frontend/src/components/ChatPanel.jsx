import { prettyTopic } from "../topic.js";
// Free chat with the module's teacher (explain, solve, progress). Quizzes from chat open inline.
import { useEffect, useRef, useState } from "react";
import Rich from "./Rich.jsx";
import QuizRunner from "./QuizRunner.jsx";
import { api } from "../api.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const store = {}; // keeps each module's chat while the app is open

export default function ChatPanel({ module, onChanged }) {
  const [msgs, setMsgs] = useState(() => store[module.id] || []);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [quiz, setQuiz] = useState(null);
  const endRef = useRef(null);
  useEffect(() => { store[module.id] = msgs; endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, quiz]);

  async function send(message) {
    message = message.trim();
    if (!message || busy) return;
    const history = msgs.map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: message }]);
    setText(""); setBusy(true);
    try {
      const r = await api.chat(module.id, message, history);
      setMsgs((m) => [...m, { role: "assistant", content: r.response }]);
      if (r.quiz) setQuiz(r.quiz);
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", content: e.message, error: true }]);
    } finally { setBusy(false); }
  }

  const t = module.teacher;
  return (
    <div className="chat">
      <div className="chat-log">
        {msgs.length === 0 && (
          <div className="chat-empty">
            <TeacherAvatar id={t.id} size="xl" aiTag />
            <p>Ask <b>{t.name}</b> anything about <b>{module.name}</b>: explain a concept, solve a problem step by step,
              check your progress, or say "quiz me".</p>
            <div className="chips">
              {["What should I study next?", "Show my progress", module.next_topic && `Explain ${prettyTopic(module.next_topic)}`]
                .filter(Boolean).map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}
            </div>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`msg ${m.role} ${m.error ? "error" : ""}`}>
            {m.role === "assistant" && <TeacherAvatar id={t.id} />}
            <div className="bubble"><Rich text={m.content} /></div>
          </div>
        ))}
        {busy && <div className="msg assistant"><TeacherAvatar id={t.id} /><div className="bubble typing"><i /><i /><i /></div></div>}
        {quiz && <QuizRunner moduleId={module.id} quiz={quiz}
          onDone={(r, close) => { if (r) onChanged?.(r.module); if (close) setQuiz(null); }} />}
        <div ref={endRef} />
      </div>
      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <textarea value={text} rows={1} placeholder={`Message ${t.name}…`} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
        <button className="btn primary" disabled={busy || !text.trim()}>Send</button>
      </form>
    </div>
  );
}
