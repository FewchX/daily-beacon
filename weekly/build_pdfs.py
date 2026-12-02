"""Build the ten PDF issues of The Beacon Weekly from the text files in weekly/src.

    .venv/Scripts/python weekly/build_pdfs.py

Each weekly/src/issue-NN.txt becomes weekly/pdf/weekly_NN.pdf. The issue is
laid out as HTML in the style of the website (Inter Tight, black rules, one red
accent) and printed to PDF by headless Chromium through Playwright:

    .venv/Scripts/python -m pip install -r weekly/requirements.txt
    .venv/Scripts/python -m playwright install chromium

The backend does not need any of this: it only reads the finished PDFs.

Format of an issue file:
    issue: 1                      header lines, then a blank line
    from: 2026-08-10
    to: 2026-08-16
    note: editor's note

    ## Section | Headline          one block per story
    Author | Place | 2026-08-12
    Paragraph.

    Another paragraph.

    # Numbers of the week          lines "value | text"
    # Coming up                    lines "2026-08-22 | text"
"""
import datetime as dt
import html
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OUT = ROOT / "pdf"
FONTS = "https://fonts.googleapis.com/css2?family=Inter+Tight:ital,wght@0,300..800;1,300..800&display=swap"


@dataclass
class Story:
    section: str
    headline: str
    author: str
    place: str
    date: dt.date
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class Issue:
    number: int
    start: dt.date
    end: dt.date
    note: str
    stories: list[Story] = field(default_factory=list)
    numbers: list[tuple[str, str]] = field(default_factory=list)
    coming_up: list[tuple[dt.date, str]] = field(default_factory=list)

    @property
    def week(self) -> str:
        if self.start.month == self.end.month:
            return f"{self.start.day}–{self.end.day} {self.end:%B %Y}"
        return f"{self.start.day} {self.start:%B} – {self.end.day} {self.end:%B %Y}"

    @property
    def title(self) -> str:
        return f"The Beacon Weekly No. {self.number}: {self.week}"


def parse(path: Path) -> Issue:
    head, _, body = path.read_text(encoding="utf-8").partition("\n\n")
    meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
    issue = Issue(int(meta["issue"]), dt.date.fromisoformat(meta["from"]), dt.date.fromisoformat(meta["to"]),
                  meta["note"].strip())
    part = None
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            section, headline = (x.strip() for x in line[3:].split("|", 1))
            issue.stories.append(Story(section, headline, "", "", issue.start))
            part = "byline"
        elif line.startswith("# "):
            part = "numbers" if "number" in line.lower() else "coming"
        elif not line:
            continue
        elif part == "byline":
            author, place, date = (x.strip() for x in line.split("|"))
            story = issue.stories[-1]
            story.author, story.place, story.date = author, place, dt.date.fromisoformat(date)
            part = "text"
        elif part == "text":
            issue.stories[-1].paragraphs.append(line)
        elif part == "numbers":
            value, text = (x.strip() for x in line.split("|", 1))
            issue.numbers.append((value, text))
        elif part == "coming":
            date, text = (x.strip() for x in line.split("|", 1))
            issue.coming_up.append((dt.date.fromisoformat(date), text))
        else:
            raise ValueError(f"{path.name}: unexpected line {line!r}")
    for s in issue.stories:
        if not (issue.start <= s.date <= issue.end) or not s.paragraphs:
            raise ValueError(f"{path.name}: check the date or the text of '{s.headline}'")
    return issue


def e(text: str) -> str:
    """Escape for HTML and use typographic apostrophes and quotes."""
    text = re.sub(r"(\w)'(\w)", "\\1’\\2", text)
    text = re.sub(r"(^|[\s(])'", "\\1‘", text)
    return html.escape(text.replace("'", "’"), quote=False)


def day(d: dt.date) -> str:
    return f"{d:%A} {d.day} {d:%B}"


CSS = """
@page { size: A4; margin: 14mm 15mm 16mm; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font-family: 'Inter Tight', Arial, sans-serif; color: #111; background: #fff;
       font-size: 9.6pt; line-height: 1.42; }
p { margin: 0 0 5pt; }
.top { display: grid; grid-template-columns: 1fr 1.4fr 1fr; gap: 12pt; padding-bottom: 6pt;
       border-bottom: 1.5pt solid #111; font-size: 8.5pt; font-weight: 500; }
.top span:nth-child(2) { color: #6B6B67; font-weight: 400; }
.top span:last-child { text-align: right; }
h1 { margin: 12pt 0 10pt; font-size: 44pt; font-weight: 700; letter-spacing: -0.05em; line-height: 0.92; }
h1 i { font-style: normal; color: #E1251B; }
.intro { display: grid; grid-template-columns: 74pt 1fr; gap: 14pt; align-items: start;
         border-top: 1.5pt solid #111; padding: 8pt 0 12pt; }
.no { font-size: 46pt; font-weight: 300; letter-spacing: -0.05em; line-height: 0.9; color: #E1251B; }
.note { font-size: 12pt; line-height: 1.35; letter-spacing: -0.01em; color: #3A3A37; margin: 0; }
.stories { columns: 2; column-gap: 16pt; border-top: 1.5pt solid #111; padding-top: 4pt; }
.story { break-inside: avoid; padding: 6pt 0 8pt; border-bottom: 0.75pt solid #D6D6D0; }
h2 { margin: 0 0 4pt; font-size: 13.5pt; font-weight: 600; letter-spacing: -0.02em; line-height: 1.12; }
.meta { font-size: 7.8pt; color: #6B6B67; margin-bottom: 5pt; }
.meta b { color: #C41F17; font-weight: 600; }
.extras { break-inside: avoid; margin-top: 12pt; border-top: 1.5pt solid #111; padding-top: 6pt; }
h3 { margin: 0 0 6pt; font-size: 13.5pt; font-weight: 600; letter-spacing: -0.02em; }
.numbers { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14pt; margin-bottom: 12pt; }
.numbers div { border-top: 0.75pt solid #111; padding-top: 4pt; }
.numbers strong { display: block; font-size: 22pt; font-weight: 300; letter-spacing: -0.04em; line-height: 1.05; }
.numbers span { font-size: 8.5pt; color: #3A3A37; }
.coming { margin: 0; padding: 0; list-style: none; }
.coming li { display: grid; grid-template-columns: 96pt 1fr; gap: 10pt; padding: 4pt 0;
             border-top: 0.75pt solid #D6D6D0; }
.coming b { font-weight: 600; }
.colophon { margin-top: 10pt; font-size: 7.5pt; color: #6B6B67; }
"""


def render(issue: Issue) -> str:
    stories = "\n".join(
        f"""<article class="story">
  <h2>{e(s.headline)}</h2>
  <div class="meta"><b>{e(s.section)}</b> · {e(s.author)} · {e(s.place)} · {day(s.date)}</div>
  {''.join(f'<p>{e(p)}</p>' for p in s.paragraphs)}
</article>""" for s in issue.stories)
    numbers = "".join(f"<div><strong>{e(v)}</strong><span>{e(t)}</span></div>" for v, t in issue.numbers)
    coming = "".join(f"<li><b>{day(d)}</b><span>{e(t)}</span></li>" for d, t in issue.coming_up)
    return f"""<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<title>{e(issue.title)}</title>
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style></head>
<body>
<header class="top"><span>The Daily Beacon</span><span>Shorter news from around Britain</span>
<span>No. {issue.number} · {issue.week}</span></header>
<h1>The Beacon Weekly<i>.</i></h1>
<section class="intro"><div class="no">{issue.number:02d}</div><p class="note">{e(issue.note)}</p></section>
<section class="stories">
{stories}
</section>
<section class="extras">
<h3>Numbers of the week</h3>
<div class="numbers">{numbers}</div>
<h3>Coming up</h3>
<ul class="coming">{coming}</ul>
<p class="colophon">The Beacon Weekly is the free weekly digest of The Daily Beacon, a fictional British news
website made for a student project. Every person, organisation and story in it is fictional.</p>
</section>
</body></html>"""


FOOTER = """<div style="width:100%; box-sizing: border-box; padding: 0 15mm; font-family: Arial, sans-serif; font-size: 7pt; color: #6B6B67;
 display: flex; justify-content: space-between;"><span>The Beacon Weekly · No. {number} · {week}</span>
<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>"""


def main() -> None:
    from playwright.sync_api import sync_playwright

    sys.stdout.reconfigure(encoding="utf-8")
    issues = [parse(p) for p in sorted(SRC.glob("issue-*.txt"))]
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        for issue in issues:
            source = Path(tmp) / f"issue-{issue.number:02d}.html"
            source.write_text(render(issue), encoding="utf-8")
            page.goto(source.as_uri(), wait_until="networkidle")
            if not page.evaluate("document.fonts.ready.then(() => document.fonts.check('600 12px \"Inter Tight\"'))"):
                print("  warning: Inter Tight did not load (no internet?), Arial is used instead")
            target = OUT / f"weekly_{issue.number:02d}.pdf"
            page.pdf(path=str(target), format="A4", print_background=True, prefer_css_page_size=True,
                     display_header_footer=True, header_template="<span></span>",
                     footer_template=FOOTER.format(number=issue.number, week=html.escape(issue.week)))
            set_metadata(target, issue)
            print(f"{target.relative_to(ROOT.parent)}: {len(issue.stories)} stories, {issue.title}")
        browser.close()


def set_metadata(path: Path, issue: Issue) -> None:
    """Chromium only writes the title; add the rest so the backend can describe the file."""
    import pymupdf

    doc = pymupdf.open(path)
    doc.set_metadata({**doc.metadata, "title": issue.title, "author": "The Daily Beacon",
                      "subject": f"Weekly digest of shorter news, {issue.week}",
                      "keywords": ", ".join(sorted({s.section for s in issue.stories}))})
    doc.saveIncr()
    doc.close()


if __name__ == "__main__":
    main()
