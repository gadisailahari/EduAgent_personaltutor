// Log in and Create account.
import { useState } from "react";
import { api } from "../api.js";
import { href, navigate } from "../router.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";
import Captcha from "../components/Captcha.jsx";

const LEVELS = ["beginner", "intermediate", "advanced"];

export default function Auth({ mode = "login", signup = "open", onDone }) {
  const isSignup = mode === "signup";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [level, setLevel] = useState("beginner");
  const [agree, setAgree] = useState(false);
  const ref = (() => { try { return localStorage.getItem("eduagent_ref") || ""; } catch { return ""; } })();
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [captcha, setCaptcha] = useState("");
  const [ckey, setCkey] = useState(0);

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      if (isSignup) await api.signup({ name, email, password, level, invite_code: code, ref, agree, captcha });
      else await api.login(email, password, captcha);
      await onDone();
      if (!location.hash.startsWith("#/m/")) navigate("/app");
    } catch (x) { setErr(x.message); setCkey((k) => k + 1); }
    finally { setBusy(false); }
  }

  return (
    <div className="gate">
      <form className="card gate-card" onSubmit={submit}>
        <Logo href={href("/")} />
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
            {signup === "code" && !ref && (<><label>Invite code</label>
              <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="EduAgent is invite-only for now" /></>)}
            {ref && <p className="ok-text small" style={{ marginTop: 10 }}><Icon name="gift" size={15} /> Invited by a friend: you'll both get bonus AI lessons.</p>}
            <label className="check"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
              <span>I'm 13 or older and I agree to the <a href={href("/terms")} target="_blank" rel="noreferrer">Terms</a> and <a href={href("/privacy")} target="_blank" rel="noreferrer">Privacy Policy</a>.</span></label>
          </>)}
          <Captcha key={ckey} onToken={setCaptcha} />
          {err && <div className="error-text">{err}</div>}
          {!isSignup && <p className="small" style={{ textAlign: "right", margin: "6px 0 0" }}><a href={href("/forgot")}>Forgot password?</a></p>}
          <button className="btn primary block" disabled={busy || !captcha || !email || !password || (isSignup && (!name.trim() || !agree))}>
            {busy ? "Please wait…" : isSignup ? "Create account" : "Log in"}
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
