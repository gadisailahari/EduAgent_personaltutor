"""
Turn non-file sources into notes the tutor can search:
  - photos / screenshots  -> Claude reads them (vision) and writes them up as Markdown
  - YouTube links         -> the video's transcript
  - Google Docs links     -> the document's text (the doc must be shared as "anyone with the link")
"""
import re
import urllib.request
from urllib.parse import urlparse, parse_qs
from llm import image_to_text

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}

PHOTO_INSTRUCTION = """This is a photo or screenshot of a student's study material (notes, slides, textbook page,
whiteboard, or homework). Transcribe it faithfully into clean Markdown:
- keep headings, lists and the original order
- write equations in LaTeX between $...$ (inline) or $$...$$ (display)
- describe any diagram or graph in one or two sentences in [Diagram: ...]
- if it is a homework/exam-style problem, transcribe the problem exactly
Return only the Markdown."""


def photo_to_markdown(data: bytes, ext: str) -> str:
    media = IMAGE_TYPES.get(ext.lower())
    if not media:
        raise ValueError(f"Unsupported image type {ext}")
    return image_to_text(data, media, PHOTO_INSTRUCTION)


def _youtube_id(url: str):
    u = urlparse(url)
    host = u.netloc.lower().replace("www.", "").replace("m.", "")
    if host == "youtu.be":
        return u.path.strip("/").split("/")[0] or None
    if host.endswith("youtube.com"):
        if u.path == "/watch":
            return parse_qs(u.query).get("v", [None])[0]
        m = re.match(r"^/(shorts|embed|live)/([^/?]+)", u.path)
        if m:
            return m.group(2)
    return None


def _youtube_transcript(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise RuntimeError("YouTube support isn't installed (youtube-transcript-api).")
    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        parts = [snip.text for snip in fetched]
    except Exception as e:
        raise RuntimeError("Couldn't get this video's transcript. It may have captions turned off, or YouTube "
                           f"may be blocking the server. ({type(e).__name__})")
    text = " ".join(p.replace("\n", " ") for p in parts)
    # break into readable paragraphs
    sentences = re.split(r"(?<=[.!?])\s+", text)
    paras, cur = [], []
    for s in sentences:
        cur.append(s)
        if len(" ".join(cur)) > 600:
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return "\n\n".join(paras)


def _google_doc_text(url: str) -> str:
    m = re.search(r"/document/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError("That doesn't look like a Google Docs link.")
    export = f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt"
    req = urllib.request.Request(export, headers={"User-Agent": "EduAgent/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read(5 * 1024 * 1024).decode("utf-8", errors="ignore")      # 5 MB is plenty for a doc
    except Exception:
        raise RuntimeError("Couldn't open that Google Doc. Make sure it's shared as 'Anyone with the link can view'.")
    if "<html" in text[:500].lower():
        raise RuntimeError("Google asked for a sign-in. Share the doc as 'Anyone with the link can view'.")
    return text


def link_to_notes(url: str):
    """Returns (title, markdown_text, kind)."""
    url = url.strip()
    vid = _youtube_id(url)
    if vid:
        return f"YouTube {vid}", f"# Lecture transcript\n\nSource: {url}\n\n" + _youtube_transcript(vid), "youtube"
    if "docs.google.com/document" in url:
        text = _google_doc_text(url)
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "Google Doc")
        return first[:60], f"Source: {url}\n\n{text}", "gdoc"
    raise ValueError("Paste a YouTube link or a Google Docs link.")
