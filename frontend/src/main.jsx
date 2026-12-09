import { createRoot } from "react-dom/client";
import "katex/dist/katex.min.css";
import "./styles.css";
import App from "./App.jsx";
import AdminApp from "./admin/AdminApp.jsx";

// Two sites in one build: /admin is the admin console, everything else is the student app.
const isAdmin = window.location.pathname.replace(/\/+$/, "") === "/admin";
createRoot(document.getElementById("root")).render(isAdmin ? <AdminApp /> : <App />);
