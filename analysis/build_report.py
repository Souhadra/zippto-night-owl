"""Build report/report.pdf, report/cfo_memo.pdf and HTML previews from Markdown.

Usage: python analysis/build_report.py
Needs: Python markdown package + Microsoft Edge or Google Chrome (headless print-to-pdf).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import markdown
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
OUT = ROOT / "outputs"

CSS = """
@page { size: A4; margin: 13mm 12mm 14mm 12mm; }
* { box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
       color: #18222f; font-size: 10.2px; line-height: 1.44; max-width: 100%; }
h1 { color: #1f3a5f; font-size: 24px; line-height: 1.15; margin: 0 0 6px 0; border-bottom: 3px solid #178f8f; padding-bottom: 8px; }
h2 { color: #1f3a5f; font-size: 16px; margin-top: 20px; margin-bottom: 7px; border-bottom: 1px solid #d8dee6; padding-bottom: 3px; page-break-after: avoid; }
h3 { color: #178f8f; font-size: 12.5px; margin: 13px 0 5px 0; page-break-after: avoid; }
p { margin: 5px 0 7px 0; }
ul, ol { margin: 4px 0 8px 0; padding-left: 19px; }
li { margin: 2px 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px 0; font-size: 8.8px; page-break-inside: avoid; }
th { background: #1f3a5f; color: white; text-align: left; padding: 4px 5px; font-weight: 600; border: 1px solid #1f3a5f; }
td { padding: 3.5px 5px; border: 1px solid #d8dee6; vertical-align: top; }
tr:nth-child(even) td { background: #f5f8fb; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.8px; background: #eef2f6; padding: 1px 3px; border-radius: 3px; }
pre { background: #f4f7fa; border: 1px solid #d8dee6; border-left: 3px solid #178f8f; padding: 7px 9px; overflow-x: auto; white-space: pre-wrap; page-break-inside: avoid; margin: 6px 0 10px 0; }
pre code { background: transparent; padding: 0; font-size: 8.5px; line-height: 1.35; }
img { max-width: 100%; max-height: 420px; display: block; margin: 8px auto 12px auto; page-break-inside: avoid; }
a { color: #178f8f; text-decoration: none; }
blockquote { border-left: 3px solid #e09f3e; margin: 8px 0; padding: 4px 10px; background: #fff9ef; }
hr { border: none; border-top: 1px solid #d8dee6; margin: 14px 0; }
.memo h1 { font-size: 21px; }
.memo body, .memo { font-size: 10.4px; line-height: 1.38; }
.memo h2 { font-size: 13.5px; margin-top: 11px; margin-bottom: 4px; }
.memo p { margin: 4px 0 5px 0; }
.memo ul, .memo ol { margin: 3px 0 5px 0; padding-left: 17px; }
.memo li { margin: 1.5px 0; }
.pagebreak { page-break-before: always; }
@media print { h2 { page-break-after: avoid; } table, img, pre { page-break-inside: avoid; } }
"""


def find_browser() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("google-chrome") or "", shutil.which("chromium") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise RuntimeError("No Edge/Chrome browser found for HTML->PDF")


def embed_images(html: str) -> str:
    def repl(m):
        src = m.group(1)
        if src.startswith("data:"):
            return m.group(0)
        p = (REPORT / src).resolve()
        if not p.exists():
            return m.group(0)
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        data = base64.b64encode(p.read_bytes()).decode()
        return f'src="data:{mime};base64,{data}"'
    return re.sub(r'src="([^"]+)"', repl, html)


def render(md_text: str, title: str, memo: bool = False) -> str:
    body = markdown.markdown(md_text, extensions=["tables", "fenced_code", "sane_lists", "toc"])
    body = embed_images(body)
    cls = "memo" if memo else "doc"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>{title}</title><style>{CSS}</style></head><body class="{cls}">{body}</body></html>"""


def html_to_pdf(html_path: Path, pdf_path: Path, browser: str):
    url = html_path.resolve().as_uri()
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
           "--run-all-compositor-stages-before-draw", "--virtual-time-budget=4000",
           f"--print-to-pdf={pdf_path}", url]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not pdf_path.exists():
        # Older Edge/Chrome fallback
        cmd = [browser, "--headless", "--disable-gpu", "--no-sandbox", "--print-to-pdf-no-header",
               f"--print-to-pdf={pdf_path}", url]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not pdf_path.exists():
        raise RuntimeError(f"PDF not created: {res.stderr[:500]}")


def page_count(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b", data))


def load_links() -> dict[str, str]:
    """Resolve {{REPO_URL}} / {{DASHBOARD_URL}} in report.md.

    Precedence: env var > report/links.json > neutral placeholder.
    Env vars: ZIPPTO_REPO_URL, ZIPPTO_DASHBOARD_URL. Bare URLs become autolinks.
    """
    links: dict[str, str] = {}
    f = REPORT / "links.json"
    if f.exists():
        links.update(json.loads(f.read_text(encoding="utf-8")))
    for key, env in [("repo_url", "ZIPPTO_REPO_URL"), ("dashboard_url", "ZIPPTO_DASHBOARD_URL")]:
        if os.environ.get(env):
            links[key] = os.environ[env].strip()
    links.setdefault("repo_url", "public GitHub repository (link on submission page)")
    links.setdefault("dashboard_url", "Streamlit app (`dashboard/app.py`); live URL on submission page")
    for key, val in list(links.items()):
        if val.startswith(("http://", "https://")):
            links[key] = f"<{val}>"
    return links


# --- Build main report with Appendix A (all SQL queries) --------------------
md_text = (REPORT / "report.md").read_text(encoding="utf-8")
links = load_links()
answers = pd.read_csv(OUT / "answer_table.csv")
appendix = ["\n<div class=\"pagebreak\"></div>\n"]
for _, r in answers.iterrows():
    appendix.append(f"### {r.q_no} — {r.question}\n\n**Answer:** {r.answer}\n\n```sql\n{r.sql_query};\n```\n\n")
md_full = md_text + "\n".join(appendix)
md_full = md_full.replace("{{REPO_URL}}", links["repo_url"]).replace("{{DASHBOARD_URL}}", links["dashboard_url"])
(REPORT / "report_with_sql.md").write_text(md_full, encoding="utf-8")

browser = find_browser()

report_html = render(md_full, "Zippto Night Owl — Report")
(REPORT / "report.html").write_text(report_html, encoding="utf-8")
html_to_pdf(REPORT / "report.html", REPORT / "report.pdf", browser)

memo_md = (REPORT / "cfo_memo.md").read_text(encoding="utf-8")
memo_html = render(memo_md, "Zippto Night Owl — CFO memo", memo=True)
(REPORT / "cfo_memo.html").write_text(memo_html, encoding="utf-8")
html_to_pdf(REPORT / "cfo_memo.html", REPORT / "cfo_memo.pdf", browser)

print("report.pdf pages:", page_count(REPORT / "report.pdf"),
      "size KB:", round((REPORT / "report.pdf").stat().st_size / 1024, 1))
print("cfo_memo.pdf pages:", page_count(REPORT / "cfo_memo.pdf"),
      "size KB:", round((REPORT / "cfo_memo.pdf").stat().st_size / 1024, 1))
