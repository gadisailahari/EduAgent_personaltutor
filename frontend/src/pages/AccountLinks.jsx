// Pages opened from email links (and "Forgot password?"): no login needed.
import { useEffect, useState } from "react";
import Captcha from "../components/Captcha.jsx";
import { api } from "../api.js";
import { href, navigate } from "../router.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

function Card({ children }) {
  return (
    <div className="gate">
      <div className="card gate-card">
        <Logo href={href("/")} />
        {children}
      </div>
    </div>
  );
}

export function Forgot({ emailEnabled }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [captcha, setCaptcha] = useState("");
  const [ckey, setCkey] = useState(0);
  return (
    <Card>
      <h2>Reset your password</h2>
      {sent ? (<>
        <p>If <b>{email}</b> has an account, a reset link is on its way. It works for 2 hours. Check your spam folder too.</p>
        {!emailEnabled && <p className="muted small">Email isn't switched on for this site yet, so ask the site owner to send you a reset link.</p>}
        <a className="btn block" href={href("/login")}>Back to log in</a>
      </>) : (
        <form onSubmit={async (e) => { e.preventDefault(); setBusy(true); setErr(""); try { await api.forgot(email, captcha); setSent(true); } catch (x) { setErr(x.message); setCkey((k) => k + 1); } finally { setBusy(false); } }}>
          <p className="muted">Enter your account's email and we'll send you a link to choose a new password.</p>
          <label>Email</label><input type="email" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
          <Captcha key={ckey} onToken={setCaptcha} />
          {err && <div className="error-text">{err}</div>}
          <button className="btn primary block" disabled={busy || !email || !captcha}>{busy ? "Sending…" : "Send reset link"}</button>
          <p className="muted small center" style={{ marginTop: 14 }}><a href={href("/login")}>Back to log in</a></p>
        </form>
      )}
    </Card>
  );
}

export function Reset({ token, onDone }) {
  const [pw, setPw] = useState(""); const [pw2, setPw2] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  return (
    <Card>
      <h2>Choose a new password</h2>
      <form onSubmit={async (e) => {
        e.preventDefault(); if (pw !== pw2) { setErr("The two passwords don't match."); return; }
        setBusy(true); setErr("");
        try { await api.resetPassword(token, pw); await onDone(); navigate("/app"); } catch (x) { setErr(x.message); setBusy(false); }
      }}>
        <label>New password</label><input type="password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} placeholder="At least 8 characters" autoComplete="new-password" />
        <label>Type it again</label><input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
        {err && <div className="error-text">{err} {err.includes("expired") && <a href={href("/forgot")}>Get a new link</a>}</div>}
        <button className="btn primary block" disabled={busy || !pw || !pw2}>{busy ? "Saving…" : "Save and log in"}</button>
      </form>
    </Card>
  );
}

export function Verify({ token, loggedIn, onDone }) {
  const [state, setState] = useState("working");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.verifyEmail(token).then(() => { setState("done"); onDone?.(); }).catch((e) => { setErr(e.message); setState("error"); });
  }, [token]);
  return (
    <Card>
      {state === "working" && <><span className="spinner big" /><h2>Confirming your email…</h2></>}
      {state === "done" && <><div className="limit-ico ok"><Icon name="circle-check" size={40} strokeWidth={1.6} /></div><h2>Email confirmed!</h2>
        <p className="muted">Your free AI lessons with Mia are unlocked.</p>
        <a className="btn primary block" href={href(loggedIn ? "/app" : "/login")}>{loggedIn ? "Start learning" : "Log in"}</a></>}
      {state === "error" && <><h2>That link didn't work</h2><p className="error-text">{err}</p>
        <p className="muted small">Log in and use "Resend email" in the banner at the top to get a fresh link.</p>
        <a className="btn block" href={href(loggedIn ? "/app" : "/login")}>Continue</a></>}
    </Card>
  );
}
