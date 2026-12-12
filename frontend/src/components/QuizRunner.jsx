import { prettyTopic } from "../topic.js";
// One-question-at-a-time quiz, then results with feedback.
import { useState } from "react";
import Rich from "./Rich.jsx";
import { api } from "../api.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

export default function QuizRunner({ moduleId, quiz, onDone, onLesson }) {
  const [i, setI] = useState(0);
  const [answers, setAnswers] = useState(() => quiz.questions.map(() => null));
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const q = quiz.questions[i];
  const last = i === quiz.questions.length - 1;

  async function submit() {
    setBusy(true); setError("");
    try {
      const r = await api.submitQuiz(moduleId, quiz.id, answers);
      setResult(r.result);
      onDone?.(r);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  if (result) {
    const passed = result.percentage >= 70;
    return (
      <div className="quiz card">
        <div className={`score ${passed ? "good" : "meh"}`}>
          <div className="score-num">{result.score}/{result.total}</div>
          <div>
            <h3 className="row">{passed ? <><Icon name="party-popper" size={22} /> Topic passed!</> : <><Icon name="trending-up" size={22} /> Good effort, keep going</>}</h3>
            <p className="muted">{passed ? `"${prettyTopic(quiz.topic)}" is marked as passed on your roadmap.`
              : `"${prettyTopic(quiz.topic)}" is marked for review. A quick lesson will help.`}</p>
          </div>
        </div>
        <ol className="feedback-list">
          {result.feedback_items.map((f, k) => (
            <li key={k} className={f.correct ? "ok" : "bad"}>
              <div className="fq"><span className={f.correct ? "ok-text" : "error-text"}><Icon name={f.correct ? "circle-check" : "circle-x"} size={18} /></span><Rich inline text={f.question} /></div>
              {!f.correct && <div className="fa">Correct answer: <Rich inline text={f.correct_answer} /></div>}
              <Rich className="ff" text={f.feedback} />
            </li>
          ))}
        </ol>
        <div className="row wrap">
          {!passed && onLesson && <button className="btn primary" onClick={onLesson}><Icon name="presentation" size={16} /> Teach me this again</button>}
          <button className="btn" onClick={() => onDone?.(null, true)}>Done</button>
        </div>
      </div>
    );
  }

  return (
    <div className="quiz card">
      <div className="quiz-head">
        <span className="pill"><Icon name="clipboard-check" size={14} /> {prettyTopic(quiz.topic)}</span>
        <span className="muted">Question {i + 1} of {quiz.questions.length}</span>
      </div>
      <div className="progress-line thin"><div style={{ width: `${((i + 1) / quiz.questions.length) * 100}%` }} /></div>
      <h3 className="question"><Rich inline text={q.question} /></h3>
      <div className="options">
        {q.options.map((opt) => (
          <button key={opt} className={`option ${answers[i] === opt ? "picked" : ""}`}
            onClick={() => setAnswers((a) => a.map((x, k) => (k === i ? opt : x)))}>
            <Rich inline text={opt} />
          </button>
        ))}
      </div>
      {error && <div className="error-text">{error}</div>}
      <div className="row between">
        <button className="btn ghost" disabled={i === 0} onClick={() => setI(i - 1)}><Icon name="arrow-left" size={16} /> Back</button>
        {last
          ? <button className="btn primary" disabled={busy || answers.some((a) => a === null)} onClick={submit}>
              {busy ? "Marking…" : "Submit answers"}</button>
          : <button className="btn primary" disabled={answers[i] === null} onClick={() => setI(i + 1)}>Next <Icon name="arrow-right" size={16} /></button>}
      </div>
    </div>
  );
}
