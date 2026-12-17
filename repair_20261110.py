#!/usr/bin/env python3
"""补齐 2026-11-10 批次里因 ROCm 首载失败而没生成摘要的 7 篇（含 4 篇历史遗留）。"""
import sys, re, logging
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
YEAR = 2026
NEED = [2784, 2785, 2801, 2435, 2436, 2452, 2473]
MD = ROOT / "reports" / f"eprint_{YEAR}.md"
cfg = load_config(ROOT / "config.yaml")
print(f"think={cfg.llm.think} model={cfg.llm.model_name}")
rebuilt = {}
for n in NEED:
    pid = f"{YEAR}/{n}"
    try:
        p = scrape_paper_page(YEAR, n)
        s = summarize_paper(p, cfg.llm)
        is_match, kws = match_keywords(p, cfg.keywords)
        rebuilt[pid] = PaperWithSummary(paper=p, summary=s, is_keyword_match=is_match, matched_keywords=kws)
        bad = "Summary generation failed" in (s.contributions or "")
        print(f"  [{'BAD' if bad else 'OK '}] {pid}  {p.title[:55]}")
    except Exception as e:
        print(f"  [ERR] {pid}: {e}")
md = MD.read_text(encoding="utf-8")
entry_re = re.compile(r"### [^\n]*\[(\d{4}/\d+)\][^\n]*\n.*?\n---\n", re.DOTALL)
out, pos, n_repl = [], 0, 0
for m in entry_re.finditer(md):
    pid = m.group(1); block = m.group(0)
    if "Summary generation failed" in block and pid in rebuilt and "Summary generation failed" not in (rebuilt[pid].summary.contributions or ""):
        out.append(md[pos:m.start()]); out.append(_format_paper_entry(rebuilt[pid])); pos = m.end(); n_repl += 1
out.append(md[pos:])
new_md = "".join(out)
MD.write_text(new_md, encoding="utf-8")
print(f"replaced {n_repl} entries")
generate_html_report(MD)
print(f"remaining failed: {new_md.count(chr(83)+'ummary generation failed')}")