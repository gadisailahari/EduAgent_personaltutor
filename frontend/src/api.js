// Small wrapper around fetch for the EduAgent API.
export class ApiError extends Error {
  constructor(message, status, limit) { super(message); this.status = status; this.limit = limit; }
}

async function request(method, url, body, isForm = false) {
  const opts = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    if (isForm) opts.body = body;
    else { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  }
  let res;
  try { res = await fetch(url, opts); }
  catch { throw new ApiError("Can't reach the server. Check your connection.", 0); }
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (res.status === 401 && !url.includes("/api/auth/")) window.dispatchEvent(new Event("eduagent:signin"));
  if (!res.ok) throw new ApiError(data.error || `Request failed (${res.status})`, res.status, data.limit);
  return data;
}

const m = (id) => `/api/modules/${encodeURIComponent(id)}`;

export const api = {
  session: () => request("GET", "/api/session"),
  signup: (d) => request("POST", "/api/auth/signup", d),
  login: (email, password, captcha) => request("POST", "/api/auth/login", { email, password, captcha }),
  logout: () => request("POST", "/api/auth/logout"),
  forgot: (email, captcha) => request("POST", "/api/auth/forgot", { email, captcha }),
  resetPassword: (token, password) => request("POST", "/api/auth/reset", { token, password }),
  verifyEmail: (token) => request("POST", "/api/auth/verify", { token }),
  resendVerify: () => request("POST", "/api/auth/resend"),
  feedback: (message, page) => request("POST", "/api/feedback", { message, page }),
  checkout: (plan, period) => request("POST", "/api/plans/checkout", { plan, period }),
  adminResetLink: (uid) => request("POST", `/api/admin/users/${uid}/reset-link`),
  adminFeedback: (fid, done) => request("POST", `/api/admin/feedback/${fid}`, { done }),
  me: () => request("GET", "/api/me"),
  updateMe: (d) => request("PATCH", "/api/me", d),
  deleteAccount: (password) => request("DELETE", "/api/me", { password }),
  teachers: () => request("GET", "/api/teachers"),
  usage: () => request("GET", "/api/usage"),
  adminUsers: () => request("GET", "/api/admin/users"),
  adminSetPlan: (uid, plan) => request("PATCH", `/api/admin/users/${uid}`, { plan }),
  adminRequest: (rid, action) => request("POST", `/api/admin/requests/${rid}`, { action }),
  plans: () => request("GET", "/api/plans"),
  plannerPreview: (answers, module_id, today) => request("POST", "/api/planner/preview", { answers, module_id, today }),
  savePlan: (mid, body) => request("PUT", `/api/modules/${mid}/plan`, body),
  deletePlan: (mid) => request("DELETE", `/api/modules/${mid}/plan`),
  planTip: (mid, tid, action) => request("POST", `/api/modules/${mid}/plan/tips/${tid}`, { action }),
  requestPlan: (plan, note, period) => request("POST", "/api/plans", { plan, note, period }),
  cancelPlanRequest: () => request("DELETE", "/api/plans"),
  modules: () => request("GET", "/api/modules"),
  createModule: (d) => request("POST", "/api/modules", d),
  module: (id) => request("GET", m(id)),
  updateModule: (id, d) => request("PATCH", m(id), d),
  deleteModule: (id) => request("DELETE", m(id)),
  saveTopics: (id, text) => request("PUT", `${m(id)}/topics`, { text }),
  draftTopics: (id) => request("POST", `${m(id)}/topics/draft`),
  uploadNotes: (id, files) => {
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    return request("POST", `${m(id)}/notes`, fd, true);
  },
  pasteNotes: (id, title, text) => request("POST", `${m(id)}/notes/text`, { title, text }),
  linkNotes: (id, url) => request("POST", `${m(id)}/notes/link`, { url }),
  deleteNote: (id, fname) => request("DELETE", `${m(id)}/notes/${encodeURIComponent(fname)}`),
  lesson: (id, topic, req = "", opts = {}) => request("POST", `${m(id)}/lesson`, { topic, request: req, ...opts }),
  askLesson: (id, title, steps, question) => request("POST", `${m(id)}/lesson/ask`, { title, steps, question }),
  quiz: (id, topic) => request("POST", `${m(id)}/quiz`, { topic }),
  submitQuiz: (id, qid, answers) => request("POST", `${m(id)}/quiz/${qid}/submit`, { answers }),
  chat: (id, message, history) => request("POST", `${m(id)}/chat`, { message, history }),
  report: (id) => request("GET", `${m(id)}/report`),
};
