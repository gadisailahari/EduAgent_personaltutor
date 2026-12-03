// Topics are stored in lowercase (for matching). Show them in sentence case with acronyms restored.
const ACRONYMS = new Set(["ai", "llm", "llms", "rag", "api", "apis", "ml", "nlp", "cnn", "cnns", "rnn", "rnns", "gpu", "cpu",
  "sql", "html", "css", "ui", "ux", "dna", "rna", "atp", "sn1", "sn2", "e1", "e2", "gdp", "usa", "uk", "eu", "it", "os", "http", "json", "aws"]);
export function prettyTopic(t) {
  if (!t) return "";
  const s = String(t).split(" ").map((w) => (ACRONYMS.has(w.toLowerCase()) && w !== "it" ? w.toUpperCase() : w)).join(" ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
