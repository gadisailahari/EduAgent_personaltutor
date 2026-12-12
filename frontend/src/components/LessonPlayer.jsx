// Plays a blackboard lesson: speaks each step, draws its board elements in time, lets the learner interrupt.
import { useEffect, useRef, useState } from "react";
import Board from "./Board.jsx";
import { speak, stopSpeaking, estimateSeconds, speechSupported } from "../speech.js";
import { api } from "../api.js";

const QUICK = ["Give me another example", "Explain that differently", "Go slower, simpler please", "Why does that work?"];

export default function LessonPlayer({ lesson, moduleId, teacher, onQuiz, onExit, onNewLesson, onFresh, demo = false }) {
  const [steps, setSteps] = useState(lesson.steps);
  const [cur, setCur] = useState(0);
  const [upto, setUpto] = useState(0);
  const [revealed, setRevealed] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [voiceOn, setVoiceOn] = useState(speechSupported && !demo);
  const [rate, setRate] = useState(1);
  const [nonce, setNonce] = useState(0);
  const [finished, setFinished] = useState(false);
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState("");
  const [voiceIssue, setVoiceIssue] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => () => stopSpeaking(), []);
  useEffect(() => { setUpto((u) => Math.max(u, cur)); }, [cur]);

  useEffect(() => {
    const step = steps[cur];
    if (!step) return;
    if (!playing) { setRevealed(step.board.length); return; }
    let alive = true;
    const timers = [];
    setRevealed(0);
    setFinished(false);
    const n = step.board.length;
    const dur = estimateSeconds(step.say, rate) * 1000;
    for (let i = 0; i < n; i++) {
      timers.push(setTimeout(() => alive && setRevealed(i + 1), 350 + (i * dur * 0.7) / Math.max(n, 1)));
    }
    const advance = () => {
      if (!alive) return;
      setRevealed(n);
      if (cur < steps.length - 1) timers.push(setTimeout(() => alive && setCur((c) => c + 1), demo ? 1600 : 900));
      else if (demo) timers.push(setTimeout(() => { if (alive) { setUpto(0); setCur(0); setNonce((x) => x + 1); } }, 4000));
      else { setPlaying(false); setFinished(true); }
    };
    if (voiceOn) {
      speak(step.say, rate).then((r) => {
        if (!alive) return;
        if (r === "failed") { setVoiceOn(false); setVoiceIssue(true); }   // fall back to silent, timed playback
        else advance();
      }).catch(() => {});
    }
    else timers.push(setTimeout(advance, dur + (demo ? 800 : 400)));
    return () => { alive = false; timers.forEach(clearTimeout); stopSpeaking(); };
  }, [cur, playing, voiceOn, rate, steps, nonce]);

  const go = (i) => { if (i < 0 || i >= steps.length) return; setCur(i); setPlaying(true); setNonce((x) => x + 1); };

  async function ask(q) {
    q = q.trim();
    if (!q || asking) return;
    stopSpeaking();
    setPlaying(false);
    setAsking(true);
    setError("");
    try {
      const r = await api.askLesson(moduleId, lesson.title, steps.slice(0, cur + 1).map(({ title, say }) => ({ title, say })), q);
      const extra = r.steps.map((s, i) => ({ ...s, asked: true, question: i === 0 ? q : "" }));
      setSteps((prev) => [...prev.slice(0, cur + 1), ...extra, ...prev.slice(cur + 1)]);
      setUpto((u) => (u > cur ? u + extra.length : cur + 1));
      setCur((c) => c + 1);
      setQuestion("");
      setPlaying(true);
    } catch (e) {
      setError(e.message);
    } finally {
      setAsking(false);
    }
  }

  const step = steps[cur];
  const progress = ((cur + (finished ? 1 : 0)) / steps.length) * 100;

  return (
    <div className={`player ${demo ? "demo" : ""}`}>
      {!demo && (
        <div className="player-top">
          <button className="btn ghost sm" onClick={onExit}>← Back</button>
          <div className="player-title">
            <strong>{lesson.title}</strong>
            <span className="muted">Step {cur + 1} of {steps.length}{lesson.used_notes ? " · from your notes" : ""}
              {lesson.saved && <> · 💾 saved lesson{onFresh && <> · <a href="#" onClick={(e) => { e.preventDefault(); onFresh(); }}>↻ new version</a></>}</>}
              {lesson.trial_left !== undefined && <> · ✨ free AI lesson ({lesson.trial_left} left)</>}
              {lesson.depth && lesson.depth !== "standard" && <> · {{ glimpse: "⚡ Glimpse", focused: "🎯 Focused", deep: "🔭 Deep dive" }[lesson.depth]}</>}</span>
          </div>
          <div className="player-opts">
            {speechSupported && (
              <button className={`btn sm ${voiceOn ? "primary" : "ghost"}`} onClick={() => { setVoiceOn((v) => !v); setVoiceIssue(false); }}
                title="Teacher speaks aloud">{voiceOn ? "🔊 Voice on" : "🔇 Voice off"}</button>
            )}
            <select value={rate} onChange={(e) => setRate(+e.target.value)} title="Speed" className="sm">
              <option value={0.85}>0.85×</option><option value={1}>1×</option>
              <option value={1.15}>1.15×</option><option value={1.3}>1.3×</option>
            </select>
          </div>
        </div>
      )}
      <div className="progress-line"><div style={{ width: `${progress}%` }} /></div>
      {voiceIssue && !demo && <div className="voice-note">🔇 Your browser couldn't play the voice, so subtitles only. Try Chrome, Edge or Safari, then turn 🔊 back on.</div>}

      <div className="board-frame">
        <Board steps={steps} current={cur} upto={upto} revealed={revealed} onJump={demo ? null : go} />
        {finished && !demo && (
          <div className="done-card">
            <div className="done-emoji">🎉</div>
            <h3>Lesson complete!</h3>
            <p>Lock it in with a quick quiz, or ask anything that's still fuzzy.</p>
            <div className="row center wrap">
              <button className="btn primary" onClick={onQuiz}>📝 Quiz me on this</button>
              <button className="btn" onClick={() => go(0)}>↺ Replay lesson</button>
              {onNewLesson && <button className="btn ghost" onClick={onNewLesson}>Next topic →</button>}
            </div>
          </div>
        )}
      </div>

      <div className="caption">
        <div className="caption-who">
          <span className={`avatar ${playing && voiceOn ? "talking" : ""}`}>{teacher?.emoji || "🎓"}</span>
          <span className="who-name">{teacher?.name || "Teacher"}</span>
        </div>
        <p className="caption-text">{asking ? "Let me think about that…" : step?.say}</p>
        <div className="caption-controls">
          <button className="icon-btn" onClick={() => go(cur - 1)} disabled={cur === 0} title="Previous step">⏮</button>
          <button className="icon-btn big" onClick={() => { if (playing) { stopSpeaking(); setPlaying(false); } else go(cur); }}
            title={playing ? "Pause" : "Play"}>{playing ? "⏸" : "▶"}</button>
          <button className="icon-btn" onClick={() => go(cur + 1)} disabled={cur >= steps.length - 1} title="Next step">⏭</button>
        </div>
      </div>

      {!demo && lesson.mode === "notes" && (
        <div className="ask-bar notes-mode">
          <span>📄 Teaching straight from your documents (Free plan, no AI).</span>
          <a className="btn sm" href="#/plans">⭐ Upgrade to ask questions mid-lesson</a>
        </div>
      )}
      {!demo && lesson.mode !== "notes" && (
        <div className="ask-bar">
          <div className="chips">
            {QUICK.map((q) => <button key={q} className="chip" disabled={asking} onClick={() => ask(q)}>{q}</button>)}
          </div>
          <form className="ask-form" onSubmit={(e) => { e.preventDefault(); ask(question); }}>
            <input ref={inputRef} value={question} onChange={(e) => setQuestion(e.target.value)}
              onFocus={() => { if (playing) { stopSpeaking(); setPlaying(false); } }}
              placeholder="✋ Interrupt with a question… (the lesson pauses while you type)" disabled={asking} />
            <button className="btn primary" disabled={asking || !question.trim()}>{asking ? "Thinking…" : "Ask"}</button>
          </form>
          {error && <div className="error-text">{error}</div>}
        </div>
      )}
    </div>
  );
}
