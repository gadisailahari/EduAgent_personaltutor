import { LegalLinks } from "./Legal.jsx";
import LessonPlayer from "../components/LessonPlayer.jsx";
import { href } from "../router.js";

const DEMO = {
  title: "Photosynthesis in 60 seconds", used_notes: false,
  steps: [
    { title: "The big idea", say: "Plants make their own food using light.", board: [
      { type: "heading", text: "Photosynthesis" },
      { type: "math", latex: "6\\,CO_2 + 6\\,H_2O \\xrightarrow{\\text{light}} C_6H_{12}O_6 + 6\\,O_2" }] },
    { title: "Where it happens", say: "It happens in two stages inside the chloroplast.", board: [
      { type: "diagram", mermaid: "flowchart LR\n L[Light] --> A[Light reactions]\n W[Water] --> A\n A -->|ATP and NADPH| C[Calvin cycle]\n CO[CO2] --> C\n C --> G[Glucose]\n A --> O[Oxygen out]" }] },
    { title: "Rate vs light", say: "More light speeds it up, until something else limits it.", board: [
      { type: "graph", functions: [{ expr: "10*x/(2+x)", label: "rate vs light intensity" }], x: [0, 10] },
      { type: "callout", variant: "key", text: "Check: what limits the rate once light is high?" }] },
  ],
};

const FEATURES = [
  ["🧑‍🏫", "Blackboard lessons", "Your teacher builds a full lesson and draws it step by step: equations, diagrams, graphs, code and tables."],
  ["🔊", "Teaches out loud", "Every step is spoken, with subtitles. Pause, rewind, change speed, or switch the voice off."],
  ["✋", "Interrupt any time", "Ask a question mid-lesson, or ask for another example or a different explanation. The board adds it on the spot."],
  ["📚", "Learns from your material", "PDFs, Word docs, photos of notes or homework, YouTube lectures and Google Docs."],
  ["📝", "Quizzes that track progress", "Quizzes come from your own notes. Pass a topic and it's ticked off your roadmap; miss one and it's flagged for review."],
  ["🗺️", "A roadmap for every module", "Topics in the right order, with what to study next. Drafted from your notes, or write your own."],
];

const TEACHERS = [
  ["🌱", "Ms. Mia", "Friendly & simple"], ["📐", "Professor Ada", "Structured & rigorous"],
  ["🏛️", "Socrates", "Asks you questions"], ["⚡", "Coach Max", "Practice-heavy"], ["🎯", "Dr. Kai", "Exam-focused"],
];

const FAQ = [
  ["What can I upload?", "PDF, Word (.docx), Markdown and text files, photos or screenshots (handwritten notes, slides, homework), YouTube lecture links and Google Docs shared by link."],
  ["Do I need a file to start?", "No. Create a module, type any topic or paste a homework problem, and your teacher will teach it."],
  ["Which AI powers it?", "Claude by Anthropic: Sonnet for teaching and Haiku for quick behind-the-scenes checks."],
  ["Does the voice cost extra?", "No. The voice runs in your browser, so it's free and works offline once the lesson has loaded."],
];

export default function Landing({ session }) {
  const cta = session?.user ? "Open my modules" : "Get started";
  return (
    <div className="landing">
      <nav className="lnav">
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <div className="lnav-links">
          <a href="#how">How it works</a><a href="#features">Features</a><a href="#teachers">Teachers</a><a href="#faq">FAQ</a>
        </div>
        <div className="row">{!session?.user && <a className="btn ghost" href={href("/login")}>Log in</a>}<a className="btn primary" href={href(session?.user ? "/app" : "/signup")}>{cta}</a></div>
      </nav>

      <header className="hero">
        <div className="doodles" aria-hidden="true">
          <span style={{ top: "2%", left: "24%", transform: "rotate(-4deg)" }}>a² + b² = c²</span>
          <span style={{ top: "1%", left: "60%", transform: "rotate(5deg)" }}>∫ f(x) dx</span>
          <span style={{ top: "47%", left: "45%", transform: "rotate(-10deg)", fontSize: "1.5rem" }}>→</span>
          <span style={{ bottom: "3%", left: "4%", transform: "rotate(-6deg)" }}>E = mc²</span>
          <span style={{ bottom: "4%", left: "40%", transform: "rotate(4deg)" }}>H₂O</span>
          <span style={{ bottom: "2%", right: "6%", transform: "rotate(-5deg)" }}>π ≈ 3.14</span>
        </div>
        <div className="hero-copy">
          <span className="eyebrow">Your personal AI teacher</span>
          <h1>Your notes,<br /><span className="chalk-hl">taught on a blackboard.</span></h1>
          <p className="lead">Upload your lectures, slides or homework. EduAgent's teachers explain them step by step,
            out loud, drawing as they go. Ask questions whenever you're stuck.</p>
          <div className="row wrap">
            <a className="btn primary lg" href={href(session?.user ? "/app" : "/signup")}>{cta} →</a>
            <a className="btn ghost lg" href="#how">See how it works</a>
          </div>
          <p className="muted small">Works with any subject: maths, sciences, languages, history, coding, nursing…</p>
        </div>
        <div className="hero-demo">
          <div className="demo-chrome"><span className="live-dot" />Live lesson · Ms. Mia</div>
          <LessonPlayer demo lesson={DEMO} teacher={{ emoji: "🌱", name: "Ms. Mia" }} />
        </div>
      </header>

      <section id="how" className="lsection">
        <h2>How it works</h2>
        <div className="steps3">
          {[["1", "Add your material", "Drop in PDFs, photos of notes, a YouTube lecture, or just type a topic."],
            ["2", "Your teacher builds a lesson", "It plans the topic, then teaches it on the blackboard, out loud, one chalk stroke at a time."],
            ["3", "Ask until it clicks", "Interrupt, ask for another example, then take a quiz to lock it in."]].map(([n, t, d]) => (
            <div key={n} className="card step3"><span className="num">{n}</span><h3>{t}</h3><p>{d}</p></div>
          ))}
        </div>
      </section>

      <section id="features" className="lsection alt">
        <h2>Everything you need to actually understand it</h2>
        <div className="grid3">
          {FEATURES.map(([i, t, d]) => <div key={t} className="card feature"><span className="ficon">{i}</span><h3>{t}</h3><p>{d}</p></div>)}
        </div>
      </section>

      <section id="teachers" className="lsection">
        <h2>Pick the teacher that fits how you learn</h2>
        <p className="center muted">Choose one per module, and switch whenever you like.</p>
        <div className="teacher-row">
          {TEACHERS.map(([e, n, d]) => <div key={n} className="card tcard"><span className="avatar xl">{e}</span><b>{n}</b><span className="muted">{d}</span></div>)}
        </div>
      </section>

      <section id="faq" className="lsection alt">
        <h2>Questions</h2>
        <div className="faq">
          {FAQ.map(([q, a]) => <details key={q} className="card"><summary>{q}</summary><p>{a}</p></details>)}
        </div>
      </section>

      <section className="final-cta">
        <h2>Stop rereading. Start understanding.</h2>
        <a className="btn primary lg" href={href(session?.user ? "/app" : "/signup")}>{cta} →</a>
      </section>

      <footer className="lfoot"><span className="logo-mark">🖍️</span>Edu<b>Agent</b> · personal study tutor · powered by Claude
        <LegalLinks site={session?.site} /></footer>
    </div>
  );
}
