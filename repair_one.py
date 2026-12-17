#!/usr/bin/env python3
import sys, re, logging, time
from pathlib import Path
ROOT = Path("/home/lym/ClaudeProjects/ePrintSummary")
sys.path.insert(0, str(ROOT / "src"))
logging.basicConfig(level=logging.WARNING)
from eprint_summary.config_manager import load_config
from eprint_summary.fetcher import scrape_paper_page
from eprint_summary.summarizer import summarize_paper
from eprint_summary.keyword_matcher import match_keywords
from eprint_summary.models import PaperWithSummary
from eprint_summary.report import _format_paper_entry, generate_html_report
YEAR, N = 2026, 2473
MD = ROOT / "reports" / f"eprint_{YEAR}.md"
cfg = load_config(ROOT / "config.yaml")
pid = f"{YEAR}/{N}"
p = scrape_paper_page(YEAR, N)
for attempt in range(1, 4):
    s = summarize_paper(p, cfg.llm)
    bad = "Summary generation failed" in (s.contributions or "")
    print(f"attempt {attempt}: {'BAD' if bad else 'OK'}")
    if not bad: break
    time.sleep(8)
if bad:
    print("still failing; leaving placeholder"); sys.exit(2)
m = match_keywords(p, cfg.keywords)
pws = PaperWithSummary(paper=p, summary=s, is_keyword_match=m[0], matched_keywords=m[1])
md = MD.read_text(encoding="utf-8")
er = re.compile(r"### [^\n]*\[(\d{4}/\d+)\][^\n]*\n.*?\n---\n", re.DOTALL)
out, pos, n = [], 0, 0
for mt in er.finditer(md):
    if mt.group(1) == pid and "Summary generation failed" in mt.group(0):
        out.append(md[pos:mt.start()]); out.append(_format_paper_entry(pws)); pos = mt.end(); n += 1
out.append(md[pos:])
new = "".join(out)
MD.write_text(new, encoding="utf-8")
generate_html_report(MD)
print(f"replaced {n}; remaining {new.count('ummary generation failed')}")