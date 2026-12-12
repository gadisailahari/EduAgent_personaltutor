// Public landing page: chalkboard identity, animated with plain CSS + a few small hooks (no extra libraries).
// Layout ideas adapted from 21st.dev: bento feature grid (21st.dev component 1327) and an auto-playing
// "How it works" with a progress bar and spring captions (21st.dev Sites: trigger.dev/06-section).
import { useEffect, useRef, useState } from "react";
import "./landing.css";
import { LegalLinks } from "./Legal.jsx";
import LessonPlayer from "../components/LessonPlayer.jsx";
import { ChalkShapes, Carousel3D } from "../components/Chalk3D.jsx";
import { href } from "../router.js";

const reduced = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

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

const SUBJECTS = ["Calculus", "Biology", "Python", "Organic chemistry", "Nursing", "World history", "Economics", "Physics",
  "Statistics", "Spanish", "Machine learning", "Anatomy", "Accounting", "Agentic AI", "Psychology", "Data structures"];

const TEACHERS = [
  { e: "🌱", n: "Ms. Mia", s: "Friendly & simple", q: "Let's take it one tiny step at a time. You've got this!", plan: "Plus" },
  { e: "📐", n: "Professor Ada", s: "Structured & rigorous", q: "Definition first. Then the theorem. Then the proof.", plan: "Pro" },
  { e: "🏛️", n: "Socrates", s: "Asks you questions", q: "What do you think happens if we double it? Why?", plan: "Pro" },
  { e: "⚡", n: "Coach Max", s: "Practice-heavy", q: "Enough theory. Five quick problems. Go!", plan: "Pro" },
  { e: "🎯", n: "Dr. Kai", s: "Exam-focused", q: "This comes up on exams every year. Here's the trick.", plan: "Pro" },
];

const FALLBACK_PLANS = [
  { id: "free", name: "Free", price: "$0", price_yearly: "$0", blurb: "Learn from your own documents", lessons: 0, ai: false,
    features: ["Lessons built straight from your notes", "Read aloud on the blackboard", "Fill-in-the-blank quizzes", "3 free AI lessons with Mia"] },
  { id: "plus", name: "Plus", price: "$4.99", price_yearly: "$49.90", blurb: "AI lessons with Mia", lessons: 20, ai: true,
    features: ["Everything in Free", "AI teacher: Mia", "Ask questions mid-lesson", "Chat, AI quizzes, photo notes"] },
  { id: "pro", name: "Pro", price: "$9.99", price_yearly: "$99.90", blurb: "All 5 AI teachers", lessons: 50, ai: true,
    features: ["Everything in Plus", "All 5 teachers", "More lessons each month"] },
  { id: "premium", name: "Premium", price: "$19.99", price_yearly: "$199.90", blurb: "All teachers, the most lessons", lessons: 115, ai: true,
    features: ["Everything in Pro", "The biggest monthly allowance", "Best for exam season"] },
];

const FAQ = [
  ["What can I upload?", "PDF, Word (.docx), Markdown and text files, photos or screenshots of notes, slides or homework, YouTube lecture links, and Google Docs shared by link."],
  ["Is the Free plan really free?", "Yes. Free teaches straight from your own documents: it splits them into lessons, reads them aloud on the blackboard and makes fill-in-the-blank quizzes, with no AI and no cost. New accounts also get 3 AI lessons with Mia to try."],
  ["Do I need a file to start?", "On paid plans, no: type any topic or paste a homework problem and your teacher teaches it. On Free, add your notes first, or use your free AI lessons."],
  ["Which AI powers it?", "Claude by Anthropic: Sonnet for teaching and Haiku for quick behind-the-scenes checks."],
  ["Does the voice cost extra?", "No. The voice runs in your browser, so it's free."],
  ["Can I cancel any time?", "Yes. You keep your plan until the end of the period you paid for, and your notes and progress always stay."],
];

// ---------------------------------------------------------------- small animation hooks
function useReveal() {
  useEffect(() => {
    const els = document.querySelectorAll(".lp [data-reveal]");
    if (reduced() || !("IntersectionObserver" in window)) { els.forEach((e) => e.classList.add("in")); return; }
    const io = new IntersectionObserver((entries) => entries.forEach((en) => {
      if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); }
    }), { threshold: 0.15, rootMargin: "0px 0px -40px 0px" });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, []);
}

function useInView(ref, threshold = 0.3) {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!ref.current) return;
    if (reduced() || !("IntersectionObserver" in window)) { setSeen(true); return; }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { threshold });
    io.observe(ref.current);
    return () => io.disconnect();
  }, []);
  return seen;
}

function CountUp({ to, prefix = "", suffix = "" }) {
  const ref = useRef(null);
  const seen = useInView(ref, 0.6);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!seen) return;
    if (reduced()) { setN(to); return; }
    let raf, start;
    const tick = (t) => {
      start ??= t;
      const p = Math.min(1, (t - start) / 1200);
      setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [seen]);
  return <span ref={ref}>{prefix}{n}{suffix}</span>;
}

function RotatingWord({ words }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (reduced()) return;
    const t = setInterval(() => setI((x) => (x + 1) % words.length), 2400);
    return () => clearInterval(t);
  }, []);
  return (
    <span className="rot" aria-live="polite">
      {words.map((w, k) => <span key={w} className={`rot-w ${k === i ? "on" : ""}`} aria-hidden={k !== i}>{w}</span>)}
      <span className="rot-sizer" aria-hidden="true">{words.reduce((a, b) => (b.length > a.length ? b : a))}</span>
    </span>
  );
}

// Drifting chalk dust behind the hero (tiny canvas, pauses when off-screen).
function ChalkDust() {
  const ref = useRef(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || reduced()) return;
    const ctx = c.getContext("2d");
    let w, h, raf, visible = true;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const resize = () => { w = c.clientWidth; h = c.clientHeight; c.width = w * dpr; c.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); };
    resize();
    const dots = Array.from({ length: 46 }, () => ({ x: Math.random() * w, y: Math.random() * h, r: Math.random() * 1.6 + 0.4,
      vx: (Math.random() - 0.5) * 0.15, vy: -Math.random() * 0.25 - 0.05, a: Math.random() * 0.35 + 0.08 }));
    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      for (const d of dots) {
        d.x += d.vx; d.y += d.vy;
        if (d.y < -5) { d.y = h + 5; d.x = Math.random() * w; }
        if (d.x < -5) d.x = w + 5; else if (d.x > w + 5) d.x = -5;
        ctx.globalAlpha = d.a; ctx.beginPath(); ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2); ctx.fillStyle = "#f4f1e6"; ctx.fill();
      }
      if (visible) raf = requestAnimationFrame(draw);
    };
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); } });
    io.observe(c);
    window.addEventListener("resize", resize);
    raf = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(raf); io.disconnect(); window.removeEventListener("resize", resize); };
  }, []);
  return <canvas ref={ref} className="dust" aria-hidden="true" />;
}

// Mouse-follow glow on cards.
const spotlight = (e) => {
  const r = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
  e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
};

// Gentle 3D tilt for the hero board.
function Tilt({ children }) {
  const ref = useRef(null);
  const move = (e) => {
    if (reduced() || window.innerWidth < 900) return;
    const r = ref.current.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
    ref.current.style.transform = `perspective(1200px) rotateY(${x * 5}deg) rotateX(${-y * 5}deg)`;
  };
  const leave = () => { if (ref.current) ref.current.style.transform = ""; };
  return <div ref={ref} className="tilt" onMouseMove={move} onMouseLeave={leave}>{children}</div>;
}

// ---------------------------------------------------------------- "How it works" auto-player
const STEPS = [
  { t: "Add your material", d: "Drop in PDFs, photos of notes, a YouTube lecture, or just type a topic.", icon: "📥" },
  { t: "Watch it get taught", d: "Your teacher plans the topic, then teaches it on the blackboard, out loud, one chalk stroke at a time.", icon: "🧑‍🏫" },
  { t: "Ask until it clicks", d: "Interrupt with a question, then take a quiz made from your notes to lock it in.", icon: "✅" },
];
const STEP_MS = 5200;

function HowItWorks() {
  const box = useRef(null);
  const visible = useInView(box, 0.35);
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [p, setP] = useState(0);
  useEffect(() => {
    if (!visible || !playing || reduced()) return;
    let raf, start = performance.now() - p * STEP_MS;
    const tick = (t) => {
      const q = (t - start) / STEP_MS;
      if (q >= 1) { setI((x) => (x + 1) % STEPS.length); setP(0); start = t; }
      else setP(q);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [visible, playing, i]);
  const go = (k) => { setI(k); setP(0); };
  return (
    <div className="how" ref={box}>
      <div className="how-tabs" role="tablist">
        {STEPS.map((s, k) => (
          <button key={s.t} role="tab" aria-selected={k === i} className={`how-tab ${k === i ? "on" : ""}`} onClick={() => go(k)}>
            <span className="how-n">{k + 1}</span>
            <span><b>{s.t}</b><small>{s.d}</small></span>
            <span className="how-bar"><span style={{ transform: `scaleX(${k === i ? p : k < i ? 1 : 0})` }} /></span>
          </button>
        ))}
        <button className="how-play" onClick={() => setPlaying((v) => !v)} aria-label={playing ? "Pause" : "Play"}>{playing ? "❚❚ Pause" : "▶ Play"}</button>
      </div>
      <div className="how-stage" aria-live="polite">
        {visible && <div key={i} className={`how-scene scene-${i}`}>
          {i === 0 && <SceneUpload />}
          {i === 1 && <SceneBoard />}
          {i === 2 && <SceneQuiz />}
          <div className="how-caption"><span>{STEPS[i].icon}</span>{STEPS[i].t}</div>
        </div>}
      </div>
    </div>
  );
}

function SceneUpload() {
  return (
    <div className="sc-upload">
      {[["📄", "Lecture-4.pdf"], ["🖼️", "notes-photo.jpg"], ["▶️", "YouTube lecture"], ["📝", "Homework.docx"]].map(([e, n], k) => (
        <div key={n} className="file-chip" style={{ "--d": `${k * 0.28}s`, "--y": `${(k - 1.5) * 58}px` }}><span>{e}</span>{n}</div>
      ))}
      <div className="folder"><span className="folder-ico">📚</span><b>Biology 101</b><small className="folder-count">4 files · indexed ✓</small></div>
    </div>
  );
}

function SceneBoard() {
  return (
    <div className="sc-board">
      <div className="mini-board">
        <div className="mb-title chalk-write" style={{ "--d": ".1s" }}>Photosynthesis</div>
        <div className="mb-eq chalk-write" style={{ "--d": ".9s" }}>6CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂</div>
        <svg className="mb-graph" viewBox="0 0 220 90" aria-hidden="true">
          <path d="M10 80 H210 M10 80 V8" className="axis" />
          <path d="M10 80 C 40 30, 80 18, 210 14" className="curve" />
        </svg>
        <div className="mb-sub"><span className="mb-wave"><i /><i /><i /><i /><i /></span> "More light speeds it up…"</div>
      </div>
    </div>
  );
}

function SceneQuiz() {
  return (
    <div className="sc-quiz">
      <div className="bubble me">✋ Why does it stop speeding up?</div>
      <div className="bubble teacher">Great question! Something else becomes the limit, like CO₂. Let me draw it…</div>
      <div className="quiz-card">
        <b>Quiz · Photosynthesis</b>
        {["Glucose", "Oxygen", "Nitrogen"].map((o, k) => <div key={o} className={`qopt ${k === 0 ? "right" : ""}`}>{o}{k === 0 && <span className="tick">✓</span>}</div>)}
        <div className="score"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="15" className="ring-bg" /><circle cx="18" cy="18" r="15" className="ring" /></svg><span>4/5</span></div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- page
export default function Landing({ session }) {
  useReveal();
  const [scrolled, setScrolled] = useState(false);
  const [progress, setProgress] = useState(0);
  const [yearly, setYearly] = useState(false);
  const [menu, setMenu] = useState(false);
  useEffect(() => {
    const on = () => {
      setScrolled(window.scrollY > 12);
      const max = document.documentElement.scrollHeight - window.innerHeight;
      setProgress(max > 0 ? window.scrollY / max : 0);
    };
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  const user = session?.user;
  const cta = user ? "Open my modules" : "Start learning free";
  const ctaHref = href(user ? "/app" : "/signup");
  const plans = session?.plans?.length ? session.plans : FALLBACK_PLANS;
  const trial = session?.site?.trial ?? 3;

  return (
    <div className="lp">
      <div className="scroll-bar" style={{ transform: `scaleX(${progress})` }} aria-hidden="true" />
      <nav className={`lp-nav ${scrolled ? "scrolled" : ""}`}>
        <a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
        <div className={`lp-links ${menu ? "open" : ""}`} id="lp-menu">
          {[["#how", "How it works"], ["#features", "Features"], ["#teachers", "Teachers"], ["#pricing", "Pricing"], ["#faq", "FAQ"]].map(([h, t]) =>
            <a key={h} href={h} onClick={() => setMenu(false)}>{t}</a>)}
        </div>
        <div className="row">
          {!user && <a className="btn ghost sm hide-sm" href={href("/login")}>Log in</a>}
          <a className="btn primary sm" href={ctaHref}>{user ? "My modules" : "Get started"}</a>
          <button className="menu-btn" aria-label="Menu" aria-controls="lp-menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>☰</button>
        </div>
      </nav>

      {/* ---------------- hero */}
      <header className="lp-hero">
        <ChalkDust />
        <ChalkShapes />
        <div className="glow g1" aria-hidden="true" /><div className="glow g2" aria-hidden="true" />
        <div className="float-eqs" aria-hidden="true">
          <span style={{ top: "12%", left: "4%", "--r": "-8deg", "--t": "9s" }}>a² + b² = c²</span>
          <span style={{ top: "8%", right: "8%", "--r": "6deg", "--t": "11s" }}>∫ f(x) dx</span>
          <span style={{ bottom: "14%", left: "2%", "--r": "-4deg", "--t": "10s" }}>E = mc²</span>
          <span style={{ bottom: "6%", right: "4%", "--r": "5deg", "--t": "12s" }}>π ≈ 3.14</span>
          <span style={{ top: "48%", left: "46%", "--r": "-12deg", "--t": "8s" }}>H₂O</span>
        </div>
        <div className="hero-copy">
          <span className="pill-badge" data-reveal><span className="dot" />New: {trial} free AI lessons for every account</span>
          <h1 data-reveal style={{ "--delay": ".08s" }}>
            Turn your <RotatingWord words={["lecture notes", "slide decks", "homework", "YouTube lectures", "textbook PDFs"]} />
            <br /><span className="chalk-line">into a teacher.</span>
            <svg className="scribble" viewBox="0 0 300 20" preserveAspectRatio="none" aria-hidden="true"><path d="M3 14 C 60 4, 120 18, 180 9 S 270 6, 297 12" /></svg>
          </h1>
          <p className="lead" data-reveal style={{ "--delay": ".16s" }}>EduAgent explains your material on a blackboard, out loud, drawing as it goes.
            Stuck? Raise your hand mid-lesson and ask.</p>
          <div className="row wrap" data-reveal style={{ "--delay": ".24s" }}>
            <a className="btn primary lg shine" href={ctaHref}>{cta} →</a>
            <a className="btn ghost lg" href="#how">See how it works</a>
          </div>
          <div className="trust" data-reveal style={{ "--delay": ".32s" }}>
            <span>✓ Free plan, no card</span><span>✓ Any subject</span><span>✓ Works on your phone</span>
          </div>
        </div>
        <div className="hero-demo" data-reveal style={{ "--delay": ".2s" }}>
          <Tilt>
            <div className="demo-chrome"><span className="live-dot" />Live lesson · Ms. Mia<span className="chrome-dots"><i /><i /><i /></span></div>
            <LessonPlayer demo lesson={DEMO} teacher={{ emoji: "🌱", name: "Ms. Mia" }} />
          </Tilt>
          <div className="float-chip c1">✋ “Why does it level off?”</div>
          <div className="float-chip c2">📝 Quiz · 4/5 <span className="ok">✓</span></div>
          <div className="float-chip c3">🔊 Reading aloud</div>
        </div>
      </header>

      {/* ---------------- subjects marquee */}
      <section className="marquee" aria-label="Subjects">
        <div className="marquee-track">
          {[...SUBJECTS, ...SUBJECTS].map((s, k) => <span key={k} aria-hidden={k >= SUBJECTS.length}>{s}<i>✦</i></span>)}
        </div>
      </section>

      {/* ---------------- stats */}
      <section className="stats">
        {[[5, "", "", "teachers with their own style"], [9, "", "", "kinds of blackboard drawings"], [6, "", "", "ways to add your material"], [0, "$", "", "to start learning"]].map(([n, pre, suf, label], k) => (
          <div key={label} className="stat" data-reveal style={{ "--delay": `${k * 0.08}s` }}>
            <b><CountUp to={n} prefix={pre} suffix={suf} /></b><span>{label}</span>
          </div>
        ))}
      </section>

      {/* ---------------- how it works */}
      <section id="how" className="lp-sec">
        <div className="sec-head" data-reveal><span className="kicker">How it works</span><h2>From messy notes to “oh, I get it” in three steps</h2></div>
        <div data-reveal style={{ "--delay": ".1s" }}><HowItWorks /></div>
      </section>

      {/* ---------------- bento features */}
      <section id="features" className="lp-sec">
        <div className="sec-head" data-reveal><span className="kicker">Features</span><h2>Everything you need to actually understand it</h2></div>
        <div className="bento">
          <article className="bcard span2" onMouseMove={spotlight} data-reveal>
            <div className="bviz viz-board">
              <div className="vb-eq">f(x) = x² − 4x + 3</div>
              <svg viewBox="0 0 300 120" aria-hidden="true"><path d="M10 110 H290 M150 115 V5" className="axis" />
                <path d="M40 20 Q 150 210 260 20" className="curve" /><circle cx="150" cy="65" r="4" className="pt" /></svg>
              <span className="vb-tag t1">roots: x = 1, 3</span><span className="vb-tag t2">vertex (2, −1)</span>
            </div>
            <h3>🧑‍🏫 Blackboard lessons</h3>
            <p>Your teacher builds the whole lesson and draws it step by step: equations, diagrams, graphs, code and tables.</p>
          </article>
          <article className="bcard" onMouseMove={spotlight} data-reveal style={{ "--delay": ".08s" }}>
            <div className="bviz viz-voice"><span className="wave">{Array.from({ length: 18 }, (_, k) => <i key={k} style={{ "--k": k }} />)}</span></div>
            <h3>🔊 Teaches out loud</h3>
            <p>Every step is spoken, with subtitles. Pause, rewind, change speed, or mute.</p>
          </article>
          <article className="bcard" onMouseMove={spotlight} data-reveal>
            <div className="bviz viz-chat">
              <div className="cb me">Can you give another example?</div>
              <div className="cb them">Sure! Imagine a car speeding up…</div>
            </div>
            <h3>✋ Interrupt any time</h3>
            <p>Ask mid-lesson and the board adds the answer on the spot.</p>
          </article>
          <article className="bcard span2" onMouseMove={spotlight} data-reveal style={{ "--delay": ".08s" }}>
            <div className="bviz viz-files">
              <div className="files-row r1">{["📄 PDF", "📝 Word", "🖼️ Photos", "▶️ YouTube", "🔗 Google Docs", "✍️ Pasted text"].map((f) => <span key={f}>{f}</span>)}</div>
              <div className="files-row r2">{["✍️ Pasted text", "🔗 Google Docs", "▶️ YouTube", "🖼️ Photos", "📝 Word", "📄 PDF"].map((f) => <span key={f}>{f}</span>)}</div>
            </div>
            <h3>📚 Learns from your material</h3>
            <p>Lectures, slides, handwritten notes, homework, YouTube lectures, Google Docs. It teaches what <i>your</i> course covers.</p>
          </article>
          <article className="bcard" onMouseMove={spotlight} data-reveal>
            <div className="bviz viz-ring"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="48" className="ring-bg" /><circle cx="60" cy="60" r="48" className="ring" /></svg><b>80%</b></div>
            <h3>📝 Quizzes that track progress</h3>
            <p>Pass a topic and it's ticked off; miss one and it's flagged for review.</p>
          </article>
          <article className="bcard span2" onMouseMove={spotlight} data-reveal style={{ "--delay": ".08s" }}>
            <div className="bviz viz-map">
              {["Basics", "Agents", "Tools", "Memory", "Multi-agent"].map((t, k) => (
                <span key={t} className="node" style={{ "--k": k }}><i>{k < 3 ? "✓" : k === 3 ? "→" : ""}</i>{t}</span>
              ))}
            </div>
            <h3>🗺️ A roadmap for every module</h3>
            <p>Topics in the right order, with what to study next. Drafted from your notes, or write your own.</p>
          </article>
        </div>
      </section>

      {/* ---------------- teachers */}
      <section id="teachers" className="lp-sec">
        <div className="sec-head" data-reveal><span className="kicker">Teachers</span><h2>Pick the teacher that fits how you learn</h2>
          <p className="muted">Spin the ring, or tap a teacher to hear how they talk. Choose one per module and switch whenever you like.</p></div>
        <div data-reveal>
          <Carousel3D items={TEACHERS} label={(t) => `${t.n}: ${t.s}`} render={(t, front) => (
            <div className={`t3d ${front ? "front" : ""}`}>
              <span className="t-plan">{t.plan}</span>
              <span className="t-emoji">{t.e}</span>
              <b>{t.n}</b><span className="muted small">{t.s}</span>
              <p className="t-quote">“{t.q}”</p>
            </div>
          )} />
        </div>
        <div className="teachers">
          {TEACHERS.map((t, k) => (
            <div key={t.n} className="flip" tabIndex={0} role="group" aria-label={`${t.n}, ${t.s}, ${t.plan} plan: "${t.q}"`} data-reveal style={{ "--delay": `${k * 0.07}s` }}>
              <div className="flip-in">
                <div className="face front"><span className="t-emoji">{t.e}</span><b>{t.n}</b><span className="muted">{t.s}</span><span className="t-plan">{t.plan}</span></div>
                <div className="face back"><span className="t-emoji sm">{t.e}</span><p>“{t.q}”</p><small>{t.n}</small></div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* ---------------- pricing */}
      <section id="pricing" className="lp-sec">
        <div className="sec-head" data-reveal><span className="kicker">Pricing</span><h2>Start free. Upgrade when you want an AI teacher.</h2></div>
        <div className="period" data-reveal>
          <button className={!yearly ? "on" : ""} aria-pressed={!yearly} onClick={() => setYearly(false)}>Monthly</button>
          <button className={yearly ? "on" : ""} aria-pressed={yearly} onClick={() => setYearly(true)}>Yearly <span>2 months free</span></button>
          <span className="period-pill" style={{ transform: `translateX(${yearly ? "100%" : "0"})` }} aria-hidden="true" />
        </div>
        <div className="price-grid">
          {plans.map((p, k) => (
            <div key={p.id} className={`pcard ${p.id === "pro" ? "hot" : ""}`} onMouseMove={spotlight} data-reveal style={{ "--delay": `${k * 0.07}s` }}>
              {p.id === "pro" && <span className="hot-tag">Most popular</span>}
              <h3>{p.name}</h3>
              <div className="pprice"><span key={yearly ? "y" : "m"} className="flipnum">{yearly && p.id !== "free" ? p.price_yearly : p.price}</span>
                <small>{p.id === "free" ? "forever" : yearly ? "/year" : "/month"}</small></div>
              <p className="muted small">{p.blurb}{p.ai && p.lessons ? ` · ≈ ${p.lessons} AI lessons/mo` : ""}</p>
              <ul>{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
              <a className={`btn block ${p.id === "pro" ? "primary shine" : ""}`} href={href(user ? "/plans" : "/signup")}>
                {p.id === "free" ? "Start free" : `Choose ${p.name}`}</a>
            </div>
          ))}
        </div>
      </section>

      {/* ---------------- faq */}
      <section id="faq" className="lp-sec narrow">
        <div className="sec-head" data-reveal><span className="kicker">FAQ</span><h2>Questions</h2></div>
        <div className="faq2">
          {FAQ.map(([q, a], k) => (
            <details key={q} data-reveal style={{ "--delay": `${k * 0.05}s` }}>
              <summary>{q}<span className="plus" aria-hidden="true" /></summary>
              <div className="ans"><p>{a}</p></div>
            </details>
          ))}
        </div>
      </section>

      {/* ---------------- final cta */}
      <section className="lp-final" data-reveal>
        <div className="final-board">
          <h2>Stop rereading.<br /><span className="chalk-line">Start understanding.</span></h2>
          <p className="muted">Free to start. Bring your notes; we'll bring the chalk.</p>
          <a className="btn primary lg shine" href={ctaHref}>{cta} →</a>
          <div className="chalk-tray" aria-hidden="true"><i /><i /><i /></div>
        </div>
      </section>

      <footer className="lp-foot">
        <div><a className="logo" href={href("/")}><span className="logo-mark">🖍️</span>Edu<b>Agent</b></a>
          <p className="muted small">Your notes, taught on a blackboard. Powered by Claude.</p></div>
        <LegalLinks site={session?.site} />
      </footer>
    </div>
  );
}
