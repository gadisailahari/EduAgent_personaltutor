// Sign-in (when APP_PASSWORD is set) and first-time welcome.
import { useState } from "react";
import { api } from "../api.js";
import { href } from "../router.js";

export function Login({ onDone }) {
  const [pw, setPw] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  return (
    <div className="gate">
      <form className="card gate-card" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setErr("");
        try { await api.login(pw); onDone(); } catch (x) { setErr(x.message); } finally { setBusy(false); }
      }}>
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <h2>Welcome back</h2>
        <p className="muted">This tutor is private. Enter the password to continue.</p>
        <input type="password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Password" />
        {err && <div className="error-text">{err}</div>}
        <button className="btn primary block" disabled={busy || !pw}>{busy ? "Checking…" : "Sign in"}</button>
      </form>
    </div>
  );
}

export function Welcome({ onDone }) {
  const [name, setName] = useState(""); const [level, setLevel] = useState("beginner"); const [err, setErr] = useState("");
  return (
    <div className="gate">
      <form className="card gate-card" onSubmit={async (e) => {
        e.preventDefault(); setErr("");
        try { await api.saveLearner(name, level); onDone(); } catch (x) { setErr(x.message); }
      }}>
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <h2>Let's get you set up</h2>
        <label>What should your teachers call you?</label>
        <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" />
        <label>Your general level</label>
        <div className="seg">
          {["beginner", "intermediate", "advanced"].map((l) => (
            <button type="button" key={l} className={level === l ? "on" : ""} onClick={() => setLevel(l)}>{l}</button>
          ))}
        </div>
        {err && <div className="error-text">{err}</div>}
        <button className="btn primary block" disabled={!name.trim()}>Continue →</button>
      </form>
    </div>
  );
}
