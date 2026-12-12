// Add study material: files & photos (drag-and-drop), YouTube / Google Docs links, or pasted text.
import { useRef, useState } from "react";
import { api } from "../api.js";
import { Icon, TeacherAvatar, Logo } from "../icons.jsx";

const ACCEPT = ".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.webp,image/*";

export default function NotesPanel({ module, onChanged, compact = false }) {
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);
  const [drag, setDrag] = useState(false);
  const [url, setUrl] = useState("");
  const [pTitle, setPTitle] = useState("");
  const [pText, setPText] = useState("");
  const fileRef = useRef(null);

  async function run(label, fn) {
    setBusy(label); setMsg(null);
    try {
      const r = await fn();
      onChanged?.(r.module);
      const bits = [];
      if (r.saved?.length) bits.push(`Added ${r.saved.length} item${r.saved.length > 1 ? "s" : ""}: ${r.saved.join(", ")}`);
      if (r.problems?.length) bits.push(`Skipped: ${r.problems.join("; ")}`);
      setMsg({ ok: !r.problems?.length, text: bits.join(" · ") || "Done." });
      return true;
    } catch (e) { setMsg({ ok: false, text: e.message }); return false; }
    finally { setBusy(""); }
  }

  const upload = (files) => files?.length &&
    run(`Reading ${files.length} file${files.length > 1 ? "s" : ""}… photos take a few seconds each`, () => api.uploadNotes(module.id, files));

  return (
    <div className={`notes ${compact ? "compact" : ""}`}>
      <div className={`drop ${drag ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
        onClick={() => fileRef.current?.click()}>
        <div className="drop-icon"><Icon name="folder-up" size={34} strokeWidth={1.6} /></div>
        <b>Drop files here or click to upload</b>
        <span className="muted">PDF · Word · Markdown · text · photos & screenshots of notes or homework</span>
        <input ref={fileRef} type="file" multiple accept={ACCEPT} hidden
          onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
      </div>

      <div className="notes-row">
        <form className="card inset" onSubmit={async (e) => { e.preventDefault(); if (await run("Fetching link…", () => api.linkNotes(module.id, url))) setUrl(""); }}>
          <label className="row"><Icon name="video" size={15} /> YouTube lecture or <Icon name="file-text" size={15} /> Google Doc link</label>
          <div className="row">
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://youtube.com/watch?v=… or docs.google.com/…" />
            <button className="btn" disabled={!url.trim() || !!busy}>Add</button>
          </div>
        </form>
        <form className="card inset" onSubmit={async (e) => { e.preventDefault(); if (await run("Saving…", () => api.pasteNotes(module.id, pTitle, pText))) { setPText(""); setPTitle(""); } }}>
          <label className="row"><Icon name="clipboard-paste" size={15} /> Paste notes</label>
          <input value={pTitle} onChange={(e) => setPTitle(e.target.value)} placeholder="Title (e.g. Lecture 3)" />
          <textarea value={pText} onChange={(e) => setPText(e.target.value)} rows={3} placeholder="Paste text…" />
          <button className="btn" disabled={!pText.trim() || !!busy}>Save notes</button>
        </form>
      </div>

      {busy && <div className="status"><span className="spinner" /> {busy}</div>}
      {msg && <div className={`status ${msg.ok ? "ok" : "bad"}`}>{msg.text}</div>}

      {!compact && (
        <div className="file-list">
          <h4>Your material ({module.notes_list?.length || 0})</h4>
          {!module.notes_list?.length && <p className="muted">Nothing yet. Your teacher will use general knowledge until you add some.</p>}
          {module.notes_list?.map((f) => (
            <div key={f} className="file">
              <span>{fileIcon(f)} {f}</span>
              <button className="icon-btn" title="Remove" onClick={() => confirm(`Remove ${f}?`) && run("Removing…", () => api.deleteNote(module.id, f))} aria-label={`Remove ${f}`}><Icon name="trash" size={16} /></button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function fileIcon(f) {
  if (f.startsWith("photo ")) return <Icon name="image" size={18} />;
  if (f.startsWith("YouTube")) return <Icon name="video" size={18} />;
  if (f.endsWith(".pdf") || f.endsWith(".docx")) return <Icon name="file-text" size={18} />;
  return <Icon name="file" size={18} />;
}
