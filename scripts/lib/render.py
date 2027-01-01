"""Safe renderer and validator for pathagar's controlled Markdown subset.

Supported syntax:
- Blank-line separated paragraphs
- `## ` headings (rendered as <h2>)
- `> ` blockquotes (Arabic/Urdu/Farsi/Quranic/dua lines inside blockquotes are styled RTL)
- `**bold**` and `*italic*`
- `![caption](name.webp)` alone in a block: a figure from books/<id>/img/
"""

from __future__ import annotations

import html
import re

DECODE_ENTITIES = {"quot": '"', "lt": "<", "gt": ">", "amp": "&"}
ENTITY_RE = re.compile(r"&(quot|lt|gt|amp);")
GLUED_HEADING_RE = re.compile(r"([^\n])\n#{1,6}[ \t]+")
HEADING_LINE_RE = re.compile(r"^#{1,6}\s.*$", re.M)
HEADING_BLOCK_RE = re.compile(r"^#{1,6}\s+([\s\S]*)$")
RTL_LINE_RE = re.compile(r"^((?:…[ \t]*)?[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF«].*)$", re.M)
# Arabic inside a Bangla sentence, with its ﴿﴾ or «» brackets. An ASCII comma ends the run,
# so two quotes in a list keep their left-to-right order.
_AR = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFC"
INLINE_AR_RE = re.compile(rf"[«]*[{_AR}](?:[{_AR} \t.…:!()\-]*[{_AR}])?[»]*")
AR_LETTER_RE = re.compile(r"[\u0621-\u064A\u0671-\u06D3]")  # excludes lone honorifics like ﷺ
BENGALI_RE = re.compile(r"[\u0980-\u09FF]")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITALIC_RE = re.compile(r"\*(.+?)\*")
FOOTNOTE_RE = re.compile(r"^\([০-৯\d]+\)\s")

# A figure: a whole block that names a file in the book's img/ folder.
IMAGE_RE = re.compile(r"^!\[([^\]\n]*)\]\(([A-Za-z0-9_-]+\.(?:webp|png|jpg))\)$")

# The two halves of a paragraph cut by a page break, in rendered HTML (one block per line).
CUT_END_RE = re.compile(r'^<p( class="cut-start")?>(.*[^\s.…])\s*(?:…|\.{3})</p>$')
CUT_START_RE = re.compile(r"^<p>(?:…|\.{3})(?![.…])\s*")

# Validation patterns for bn/*.md
DISALLOWED_HEADING_RE = re.compile(r"^(?:#|###+)\s+", re.M)
FRONTMATTER_RE = re.compile(r"^\s*---\s*$", re.M)
HTML_TAG_RE = re.compile(r"</?(?:div|span|p|br|table|tr|td|script|style|a|img|h[1-6])\b", re.I)
PREAMBLE_RE = re.compile(r"^(?:here is the translation|translation:|নিচে অনুবাদ|অনুবাদ:)", re.I)


def _decode_basic(text: str) -> str:
    return ENTITY_RE.sub(lambda m: DECODE_ENTITIES[m.group(1)], text)


def _wrap_inline_arabic(m: re.Match[str]) -> str:
    run = m.group(0)
    if run.startswith("<") or not AR_LETTER_RE.search(run):
        return run
    return f'<span class="ar" dir="rtl" lang="ar">{run}</span>'


def render_blocks(text: str, img_base: str = "") -> str:
    """img_base is the relative URL from the page to the book's images."""
    if not text or not text.strip():
        return ""
    # A heading glued directly to the preceding line (no blank line) is highlighted text (Turath quirk), not a heading.
    cleaned = GLUED_HEADING_RE.sub(r"\1\n", text)
    cleaned = HEADING_LINE_RE.sub(lambda m: f"\n\n{m.group(0)}\n\n", cleaned)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", cleaned.strip()) if b.strip()]

    rendered: list[str] = []
    in_footnotes = False  # footnotes sit at the bottom of a page, up to the next heading
    for block in blocks:
        if block == "[খালি পৃষ্ঠা]":  # placeholder for a blank page
            continue
        if block == "---":  # footnote rule in transcribed src/
            in_footnotes = True
            continue
        in_footnotes = in_footnotes or block.startswith("**টীকা")
        if m := IMAGE_RE.match(block):
            alt = html.escape(m.group(1), quote=True)
            caption = INLINE_AR_RE.sub(_wrap_inline_arabic, alt) if BENGALI_RE.search(alt) else alt
            src = img_base + m.group(2)
            rendered.append(
                f'<figure><a href="{src}"><img src="{src}" alt="{alt}" loading="lazy"></a>'
                + (f"<figcaption>{caption}</figcaption>" if caption else "")
                + "</figure>"
            )
            continue
        tag = "p"
        body = block
        m = HEADING_BLOCK_RE.match(block)
        if m:
            in_footnotes = False
            tag = "h2"
            body = re.sub(r"^\*\*(.*)\*\*$", r"\1", m.group(1).strip())
        elif block.startswith(">"):
            tag = "blockquote"
            body = re.sub(r"^>[ \t]?", "", block, flags=re.M)

        body = html.escape(_decode_basic(body), quote=True)
        if tag == "blockquote":
            body = RTL_LINE_RE.sub(
                r'<span class="rtl-quote" dir="rtl">\1</span>',
                body,
            )
            body = body.replace("</span>\n", "</span>")
        if BENGALI_RE.search(body):  # not for Arabic/Urdu source pages
            body = re.sub(rf'<span class="rtl-quote".*?</span>|{INLINE_AR_RE.pattern}', _wrap_inline_arabic, body)
        body = body.replace("\n", "<br>")
        body = BOLD_RE.sub(r"<strong>\1</strong>", body)
        body = ITALIC_RE.sub(r"<em>\1</em>", body)
        # A footnote: "(১) …" or "(1) …" at the start of a paragraph.
        fn = tag == "p" and (in_footnotes or FOOTNOTE_RE.match(block))
        rendered.append(f'<{tag} class="fn">{body}</{tag}>' if fn else f"<{tag}>{body}</{tag}>")
    return "\n".join(rendered)


def join_cut_pages(pages: list[str]) -> list[str]:
    """Join a paragraph cut by a page break ("… কথা…" + "…শেষ") in a chapter's rendered pages.

    Drops both ellipses and marks the two halves; style.css runs them together as one paragraph.
    Cuts that touch a quotation or a footnote keep their ellipses.
    """
    pages = list(pages)
    for i in range(len(pages) - 1):
        head, _, last = pages[i].rpartition("\n")
        end = CUT_END_RE.match(last)
        start = CUT_START_RE.match(pages[i + 1])
        if end and start:
            cls = "cut-start cut-end" if end.group(1) else "cut-end"
            pages[i] = f'{head}\n<p class="{cls}">{end.group(2)}</p>'.lstrip("\n")
            pages[i + 1] = '<p class="cut-start">' + pages[i + 1][start.end():]
    return pages


def validate_bn_markdown(text: str, path_label: str) -> list[str]:
    """Return a list of validation error messages for a Bangla translation file."""
    errors: list[str] = []
    stripped = text.strip()
    if not stripped:
        return errors
    if stripped.startswith("---\n") or FRONTMATTER_RE.match(stripped):
        errors.append(f"{path_label}: contains YAML front-matter ('---'), which is not allowed in bn/*.md")
    if DISALLOWED_HEADING_RE.search(stripped):
        errors.append(f"{path_label}: only '##' headings are allowed (found '#' or '###+')")
    if HTML_TAG_RE.search(stripped):
        errors.append(f"{path_label}: raw HTML tags are not allowed in bn/*.md")
    if PREAMBLE_RE.match(stripped):
        errors.append(f"{path_label}: starts with a translator preamble; remove introductory meta-text")
    return errors
