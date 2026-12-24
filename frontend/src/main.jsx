import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "katex/dist/katex.min.css";
import "./styles.css";
import App from "./App.jsx";
import { registerServiceWorker, reportErrors } from "./pwa.js";

// Remember a friend's referral code from links like https://…/?ref=abc1234
try {
  const ref = new URLSearchParams(location.search).get("ref");
  if (ref) { localStorage.setItem("eduagent_ref", ref.slice(0, 20)); history.replaceState(null, "", "/" + (location.hash || "#/signup")); }
} catch { /* storage blocked */ }
registerServiceWorker();
reportErrors();

// /admin is the admin console, everything else is the student app. The console's code is only sent to that address.
const AdminApp = lazy(() => import("./admin/AdminApp.jsx"));
const isAdmin = window.location.pathname.replace(/\/+$/, "") === "/admin";
createRoot(document.getElementById("root")).render(isAdmin ? <Suspense fallback={null}><AdminApp /></Suspense> : <App />);
