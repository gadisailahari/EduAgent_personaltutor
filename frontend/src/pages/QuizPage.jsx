import { prettyTopic } from "../topic.js";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { navigate, href } from "../router.js";
import QuizRunner from "../components/QuizRunner.jsx";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

export default function QuizPage({ id, topic }) {
  const [quiz, setQuiz] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true; setQuiz(null); setError("");
    api.quiz(id, topic).then((r) => alive && setQuiz(r.quiz)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [id, topic, attempt]);

  return (
    <div className="page narrow">
      <a className="crumb" href={href(`/m/${id}`)}><Icon name="arrow-left" size={14} /> Back to module</a>
      {error && <div className="card center-card"><p className="error-text">{error}</p><button className="btn" onClick={() => setAttempt((a) => a + 1)}>Try again</button></div>}
      {!quiz && !error && <div className="card center-card"><span className="spinner" /><p>Writing a quiz on <b>{prettyTopic(topic)}</b> from your notes…</p></div>}
      {quiz && <QuizRunner moduleId={id} quiz={quiz}
        onLesson={() => navigate(`/m/${id}/lesson`, { topic })}
        onDone={(r, close) => { if (close) navigate(`/m/${id}`); }} />}
    </div>
  );
}
