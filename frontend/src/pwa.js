// Install-to-home-screen support, error reporting and optional analytics.
let deferred = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e; });
export const installPrompt = {
  available: () => !!deferred,
  show: async () => { if (!deferred) return; deferred.prompt(); await deferred.userChoice; deferred = null; },
};

export function registerServiceWorker() {
  if ("serviceWorker" in navigator && location.protocol === "https:") {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
}

// Send browser errors to the server log so they show up in Railway (and Sentry, if set up).
let sent = 0;
function report(message, stack) {
  if (sent++ > 5) return;
  fetch("/api/client-error", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: String(message).slice(0, 300), stack: String(stack || "").slice(0, 800), page: location.hash }) }).catch(() => {});
}
export function reportErrors() {
  window.addEventListener("error", (e) => report(e.message, e.error?.stack));
  window.addEventListener("unhandledrejection", (e) => report(e.reason?.message || e.reason, e.reason?.stack));
}

// Plausible analytics (privacy-friendly, no cookies) when PLAUSIBLE_DOMAIN is set.
let analyticsOn = false;
export function startAnalytics(domain) {
  if (!domain || analyticsOn) return;
  analyticsOn = true;
  const s = document.createElement("script");
  s.defer = true; s.dataset.domain = domain; s.src = "https://plausible.io/js/script.hash.js";
  document.head.appendChild(s);
}
