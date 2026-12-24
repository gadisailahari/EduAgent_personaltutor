// The admin console, served at /admin. Separate from the student site at /.
import { useEffect, useState } from "react";
import Captcha from "../components/Captcha.jsx";
import { api } from "../api.js";
import AdminPage from "./AdminPage.jsx";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

export default function AdminApp() {
  const [session, setSession] = useState(null);
  const [fatal, setFatal] = useState("");
  const load = () => api.session().then(setSession).catch((e) => setFatal(e.message));
  useEffect(() => {
    document.title = "EduAgent Admin";
    load();
    const on = () => load();
    window.addEventListener("eduagent:signin", on);
    return () => window.removeEventListener("eduagent:signin", on);
  }, []);
  const logout = async () => { await api.logout(); load(); };

  if (fatal) return <div className="gate"><div className="card gate-card"><h2>Can't reach EduAgent</h2><p className="error-text">{fatal}</p></div></div>;
  if (!session) return <div className="gate"><span className="spinner big" /></div>;
  if (!session.user) return <AdminLogin onDone={load} />;
  if (!session.user.is_admin) return (
    <div className="gate admin-gate"><div className="card gate-card">
      <div className="admin-mark"><Icon name="shield-check" size={14} /> Admin console</div>
      <h2>No admin access</h2>
      <p className="muted">You're signed in as {session.user.email}, which is a student account.</p>
      <div className="row center"><a className="btn primary" href="/#/app">Go to the student site</a><button className="btn ghost" onClick={logout}>Log out</button></div>
    </div></div>
  );
  return (
    <div className="shell admin-shell">
      <header className="topbar">
        <a className="logo" href="/admin"><span className="logo-mark"><Icon name="presentation" size={18} /></span>Edu<b>Agent</b><span className="admin-tag">Admin</span></a>
        <div className="row">
          <a className="btn ghost sm" href="/#/app" target="_blank" rel="noreferrer">Student site <Icon name="arrow-up-right" size={14} /></a>
          <span className="muted small">{session.user.email}</span>
          <button className="btn ghost sm" onClick={logout}>Log out</button>
        </div>
      </header>
      <main><AdminPage /></main>
    </div>
  );
}

function AdminLogin({ onDone }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [captcha, setCaptcha] = useState("");
  const [ckey, setCkey] = useState(0);
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const r = await api.login(email, password, captcha);
      if (!r.user?.is_admin) { await api.logout(); setError("This account doesn't have admin access. Students log in on the main site."); setBusy(false); return; }
      onDone();
    } catch (err) { setError(err.message); setBusy(false); setCkey((k) => k + 1); }
  };
  return (
    <div className="gate admin-gate">
      <form className="card gate-card" onSubmit={submit}>
        <div className="admin-mark"><Icon name="shield-check" size={14} /> Admin console</div>
        <h2>EduAgent Admin</h2>
        <p className="muted small">For the site owner only. Students log in at the <a href="/">main site</a>.</p>
        <label>Email</label><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
        <label>Password</label><input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        <Captcha key={ckey} onToken={setCaptcha} />
        {error && <div className="error-text" style={{ marginTop: 8 }}>{error}</div>}
        <button className="btn primary block" style={{ marginTop: 14 }} disabled={busy || !captcha}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </div>
  );
}
