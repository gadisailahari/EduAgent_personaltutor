// Log in and Create account.
import { useState } from "react";
import { api } from "../api.js";
import { href, navigate } from "../router.js";

const LEVELS = ["beginner", "intermediate", "advanced"];

export default function Auth({ mode = "login", signup = "open", onDone }) {
  const isSignup = mode === "signup";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [level, setLevel] = useState("beginner");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      if (isSignup) await api.signup({ name, email, password, level, invite_code: code });
      else await api.login(email, password);
      await onDone();
      if (!location.hash.startsWith("#/m/")) navigate("/app");
    } catch (x) { setErr(x.message); }
    finally { setBusy(false); }
  }

  return (
    <div className="gate">
      <form className="card gate-card" onSubmit={submit}>
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <h2>{isSignup ? "Create your account" : "Welcome back"}</h2>
        <p className="muted">{isSignup ? "Your notes, taught on a blackboard." : "Log in to continue learning."}</p>

        {isSignup && signup === "closed" ? (
          <div className="status bad">Sign-ups are closed right now. Already have an account? <a href={href("/login")}>Log in</a></div>
        ) : (<>
          {isSignup && (<><label>Your name</label>
            <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="What should your teachers call you?" autoComplete="name" /></>)}
          <label>Email</label>
          <input type="email" autoFocus={!isSignup} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" />
          <label>Password</label>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            placeholder={isSignup ? "At least 8 characters" : "Your password"} autoComplete={isSignup ? "new-password" : "current-password"} />
          {isSignup && (<>
            <label>Your general level</label>
            <div className="seg">{LEVELS.map((l) => <button type="button" key={l} className={level === l ? "on" : ""} onClick={() => setLevel(l)}>{l}</button>)}</div>
            {signup === "code" && (<><label>Invite code</label>
              <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="EduAgent is invite-only for now" /></>)}
          </>)}
          {err && <div className="error-text">{err}</div>}
          <button className="btn primary block" disabled={busy || !email || !password || (isSignup && !name.trim())}>
            {busy ? "Please wait…" : isSignup ? "Create account →" : "Log in →"}
          </button>
        </>)}
        <p className="muted small center" style={{ marginTop: 16 }}>
          {isSignup ? <>Already have an account? <a href={href("/login")}>Log in</a></>
            : <>New to EduAgent? <a href={href("/signup")}>Create an account</a></>}
        </p>
      </form>
    </div>
  );
}
