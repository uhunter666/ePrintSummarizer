#!/usr/bin/env python3
"""按编号补齐单篇失败摘要：python3 repair_by_id.py 2826 [2827 ...]"""
import sys, re, time
from pathlib import Path
ROOT = Path("/home/lym/ClaudeProjects/ePrintSummary")
sys.path.insert(0, str(ROOT / "src"))
import logging; logging.basicConfig(level=logging.ERROR)
from eprint_summary.config_manager import load_config
from eprint_summary.fetcher import scrape_paper_page
from eprint_summary.summarizer import summarize_paper
from eprint_summary.keyword_matcher import match_keywords
from eprint_summary.models import PaperWithSummary
from eprint_summary.report import _format_paper_entry, generate_html_report
YEAR = 2026
MD = ROOT / "reports" / f"eprint_{YEAR}.md"
cfg = load_config(ROOT / "config.yaml")
ids = [int(x) for x in sys.argv[1:]]
for n in ids:
    pid = f"{YEAR}/{n}"
    p = scrape_paper_page(YEAR, n)
    ok = False
    for attempt in range(1, 4):
        s = summarize_paper(p, cfg.llm)
        if "Summary generation failed" not in (s.contributions or ""):
            ok = True; break
        print(f"  {pid} attempt {attempt} 失败，重试"); time.sleep(6)
    if not ok:
        print(f"  [BAD] {pid} 三次均失败，保留占位"); continue
    m = match_keywords(p, cfg.keywords)
    pws = PaperWithSummary(paper=p, summary=s, is_keyword_match=m[0], matched_keywords=m[1])
    md = MD.read_text(encoding="utf-8")
    er = re.compile(r"### [^\n]*\[(\d{4}/\d+)\][^\n]*\n.*?\n---\n", re.DOTALL)
    out, pos, hit = [], 0, 0
    for mt in er.finditer(md):
        if mt.group(1) == pid and "Summary generation failed" in mt.group(0):
            out.append(md[pos:mt.start()]); out.append(_format_paper_entry(pws)); pos = mt.end(); hit += 1
    out.append(md[pos:])
    new = "".join(out); MD.write_text(new, encoding="utf-8")
    print(f"  [OK] {pid} 替换 {hit} 条 | {p.title[:50]}")
generate_html_report(MD)
print("剩余失败:", MD.read_text(encoding="utf-8").count("ummary generation failed"))