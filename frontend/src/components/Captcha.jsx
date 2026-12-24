// "I'm human" check (Cloudflare Turnstile) for the public forms. Shows nothing unless the site owner set its keys.
// Tokens work once: after a failed submit, give this component a new `key` so it renders a fresh check.
import { useEffect, useRef, useState } from "react";

let keyPromise;
function siteKey() {
  keyPromise ??= fetch("/api/session", { credentials: "same-origin" })
    .then((r) => r.json()).then((s) => s?.site?.captcha_site_key || "").catch(() => "");
  return keyPromise;
}

let scriptPromise;
function loadTurnstile() {
  scriptPromise ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    s.async = true;
    s.onload = () => resolve(window.turnstile);
    s.onerror = reject;
    document.head.appendChild(s);
  });
  return scriptPromise;
}

export default function Captcha({ onToken }) {
  const box = useRef(null);
  const [needed, setNeeded] = useState(false);
  useEffect(() => {
    let widget, alive = true;
    siteKey().then(async (key) => {
      if (!alive) return;
      if (!key) { onToken("off"); return; }          // no CAPTCHA on this site: forms work as before
      setNeeded(true); onToken("");
      const ts = await loadTurnstile();
      if (!alive || !box.current) return;
      widget = ts.render(box.current, {
        sitekey: key, theme: "dark",
        callback: (t) => onToken(t), "expired-callback": () => onToken(""), "error-callback": () => onToken(""),
      });
    }).catch(() => onToken(""));
    return () => { alive = false; try { if (widget !== undefined) window.turnstile?.remove(widget); } catch { /* already gone */ } };
  }, []);
  return needed ? <div ref={box} className="captcha" /> : null;
}
