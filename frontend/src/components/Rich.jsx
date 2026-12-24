// Renders markdown with $inline$ and $$display$$ maths (KaTeX), sanitised.
import { useMemo } from "react";
import { marked } from "marked";
import DOMPurify from "dompurify";
import katex from "katex";

marked.setOptions({ gfm: true, breaks: true });

export function mathHtml(latex, display = false) {
  let html;
  try {
    html = katex.renderToString(String(latex ?? ""), { displayMode: display, throwOnError: false, output: "html", strict: "ignore", trust: false });
  } catch {
    html = `<code>${String(latex ?? "").replace(/</g, "&lt;")}</code>`;
  }
  return DOMPurify.sanitize(html);      // AI-written maths is cleaned too, not just text
}

export function richHtml(text, inline = false) {
  const maths = [];
  let src = String(text ?? "")
    .replace(/\$\$([\s\S]+?)\$\$/g, (_, m) => `@@M${maths.push([m, true]) - 1}@@`)
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, m) => `@@M${maths.push([m, true]) - 1}@@`)
    .replace(/(^|[^\\])\$([^$\n]+?)\$/g, (_, pre, m) => `${pre}@@M${maths.push([m, false]) - 1}@@`)
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, m) => `@@M${maths.push([m, false]) - 1}@@`);
  let html = inline ? marked.parseInline(src) : marked.parse(src);
  html = html.replace(/@@M(\d+)@@/g, (m, i) => (maths[+i] ? mathHtml(maths[+i][0], maths[+i][1]) : m));
  return DOMPurify.sanitize(html, { ADD_ATTR: ["target"], FORBID_TAGS: ["form", "button", "textarea", "select", "style"] });   // last step, so it also covers the maths
}

export default function Rich({ text, inline = false, className = "" }) {
  const html = useMemo(() => richHtml(text, inline), [text, inline]);
  const Tag = inline ? "span" : "div";
  return <Tag className={`rich ${className}`} dangerouslySetInnerHTML={{ __html: html }} />;
}
