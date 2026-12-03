// Browser text-to-speech (free, runs on the learner's device). Splits text into sentences because
// some browsers stop long utterances part-way.
const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
export const speechSupported = !!synth && typeof SpeechSynthesisUtterance !== "undefined";

let voice = null;
function pickVoice() {
  if (!speechSupported) return null;
  const voices = synth.getVoices().filter((v) => v.lang && v.lang.toLowerCase().startsWith("en"));
  const prefer = ["Google US English", "Samantha", "Microsoft Aria", "Microsoft Jenny", "Google UK English Female", "Daniel"];
  for (const name of prefer) {
    const v = voices.find((x) => x.name.includes(name));
    if (v) return v;
  }
  return voices.find((v) => /natural|neural|premium|enhanced/i.test(v.name)) || voices[0] || null;
}
if (speechSupported) {
  voice = pickVoice();
  synth.onvoiceschanged = () => { voice = pickVoice(); };
}

export function stopSpeaking() { if (speechSupported) synth.cancel(); }

export function estimateSeconds(text, rate = 1) {
  const words = String(text || "").split(/\s+/).filter(Boolean).length;
  return Math.max(2.5, words / (2.6 * rate));
}

// Speaks text. Resolves "done" when finished, or "failed" if the browser can't speak
// (no voices, blocked by autoplay rules, or it stalls). Rejects with "cancelled" if stopped.
export function speak(text, rate = 1) {
  return new Promise((resolve, reject) => {
    if (!speechSupported || !text) return resolve("done");
    synth.cancel();
    const parts = String(text).match(/[^.!?]+[.!?]*\s*/g) || [text];
    let i = 0, finished = false, started = false;
    const end = (fn, v) => { if (!finished) { finished = true; clearTimeout(watchdog); clearTimeout(startCheck); fn(v); } };
    // Some browsers never fire events when speech is unavailable: give up after a generous limit.
    const watchdog = setTimeout(() => { synth.cancel(); end(resolve, started ? "done" : "failed"); },
      (estimateSeconds(text, rate) * 2 + 6) * 1000);
    const startCheck = setTimeout(() => { if (!started) { synth.cancel(); end(resolve, "failed"); } }, 4000);
    const next = () => {
      if (finished) return;
      if (i >= parts.length) return end(resolve, "done");
      const u = new SpeechSynthesisUtterance(parts[i++].trim());
      if (voice) u.voice = voice;
      u.rate = rate;
      u.onstart = () => { started = true; };
      u.onend = next;
      u.onerror = (e) => (e.error === "interrupted" || e.error === "canceled") ? end(reject, "cancelled") : end(resolve, "failed");
      synth.speak(u);
    };
    next();
  });
}
