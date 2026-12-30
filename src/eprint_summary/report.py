"""Markdown report generation and file management."""

import logging
import re
from datetime import datetime
from pathlib import Path

from .models import PaperWithSummary

logger = logging.getLogger(__name__)


def _generate_report_header(year: int) -> str:
    """Generate the header for a new year's report file."""
    return (
        f"# IACR ePrint 论文摘要 - {year}\n\n"
        f"> 密码学论文自动摘要，来源：[IACR ePrint Archive](https://eprint.iacr.org/{year}/)\n"
        f"> 由 [ePrint Summary Tool](https://github.com/lym/ePrintSummary) 生成\n\n"
        f"---\n"
    )


def _format_paper_entry(pws: PaperWithSummary) -> str:
    """Format a single paper entry as Markdown."""
    paper = pws.paper
    summary = pws.summary

    lines = []

    # Title with optional recommendation marker
    if pws.is_keyword_match:
        lines.append(
            f"### [推荐] [{paper.paper_id}] {paper.title}\n"
        )
        lines.append(
            f"- **匹配关键字:** {', '.join(pws.matched_keywords)}\n"
        )
    else:
        lines.append(f"### [{paper.paper_id}] {paper.title}\n")

    # Metadata
    lines.append(f"- **作者:** {', '.join(paper.authors)}\n")
    lines.append(f"- **分类:** {paper.category}\n")
    if paper.keywords:
        lines.append(f"- **关键词:** {', '.join(paper.keywords)}\n")
    lines.append(
        f"- **链接:** [论文]({paper.url}) | [PDF]({paper.pdf_url})\n"
    )

    # Summary
    lines.append("")
    if summary.core_idea:
        lines.append(f"> **核心思想:** {summary.core_idea}\n>")
        if summary.key_results:
            lines.append(f"> **关键结果:** {summary.key_results}\n>")
        if summary.novelty:
            lines.append(f"> **创新点:** {summary.novelty}\n>")
        if summary.value:
            lines.append(f"> **实际价值:** {summary.value}\n>")
        if summary.opportunities:
            lines.append(f"> **研究机会:** {summary.opportunities}")
    else:
        if summary.background:
            lines.append(f"> **研究背景:** {summary.background}\n>")
        if summary.contributions:
            lines.append(f"> **主要贡献:** {summary.contributions}\n>")
        if summary.results:
            lines.append(f"> **达到效果:** {summary.results}\n>")
        if summary.techniques:
            lines.append(f"> **技术梗概:** {summary.techniques}")

    lines.append("\n---\n")

    return "\n".join(lines)


def get_existing_paper_ids(report_path: Path) -> set[str]:
    """Scan a report file for paper IDs already written.

    Used to prevent duplicate entries in case of crashes.
    """
    if not report_path.exists():
        return set()
    content = report_path.read_text(encoding="utf-8")
    return set(re.findall(r"\[(\d{4}/\d+)\]", content))


def append_to_report(
    papers_with_summaries: list[PaperWithSummary],
    year: int,
    reports_dir: str | Path = "reports",
) -> Path:
    """Append new paper summaries to the year's report file.

    Args:
        papers_with_summaries: Papers with their summaries to append.
        year: Target year for the report file.
        reports_dir: Directory containing report files.

    Returns:
        Path to the report file.
    """
    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"eprint_{year}.md"

    # Check for existing paper IDs to avoid duplicates
    existing_ids = get_existing_paper_ids(report_path)
    new_papers = [
        pws for pws in papers_with_summaries
        if pws.paper.paper_id not in existing_ids
    ]

    if not new_papers:
        logger.info("No new papers to add to report (all already present)")
        return report_path

    # Build the new batch content
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    numbers = [pws.paper.number for pws in new_papers]
    min_num, max_num = min(numbers), max(numbers)

    batch_lines = []
    batch_lines.append(f"\n## 更新: {now}\n\n")
    batch_lines.append(f"*新增 {len(new_papers)} 篇论文 (编号 {min_num}--{max_num})*\n\n")

    # Write recommended papers first
    recommended = [p for p in new_papers if p.is_keyword_match]
    others = [p for p in new_papers if not p.is_keyword_match]

    for pws in recommended:
        batch_lines.append(_format_paper_entry(pws))
    for pws in others:
        batch_lines.append(_format_paper_entry(pws))

    new_content = "".join(batch_lines)

    # Insert new batch right after the header so newest papers are on top
    if not report_path.exists():
        header = _generate_report_header(year)
        report_path.write_text(header + new_content, encoding="utf-8")
    else:
        existing = report_path.read_text(encoding="utf-8")
        # Find the end of header (after the first "---\n")
        header_end = existing.find("---\n")
        if header_end != -1:
            header_end += len("---\n")
            updated = existing[:header_end] + new_content + existing[header_end:]
        else:
            updated = existing + new_content
        report_path.write_text(updated, encoding="utf-8")

    logger.info(
        "Appended %d papers to %s", len(new_papers), report_path
    )

    # Generate HTML version from the full Markdown report
    generate_html_report(report_path)

    return report_path


def generate_html_report(md_path: Path) -> Path:
    """Convert a Markdown report file to HTML and save alongside it.

    Also writes one HTML file per month (YYYY-MM.html) plus an index.html,
    because a single yearly page grows to several MB and freezes browsers.
    """
    from .emailer import convert_md_to_html

    md_content = md_path.read_text(encoding="utf-8")
    html_content = convert_md_to_html(md_content)
    html_path = md_path.with_suffix(".html")
    html_path.write_text(html_content, encoding="utf-8")

    try:
        _write_monthly_pages(md_path, md_content)
    except Exception as exc:
        logger.warning("monthly split failed: %s", exc)

    logger.info("HTML report generated: %s", html_path)
    return html_path


def _write_monthly_pages(md_path: Path, md_content: str) -> None:
    import re
    from .emailer import convert_md_to_html

    PAGE_ENTRIES = 60

    parts = re.split(r"(?=^## 更新: )", md_content, flags=re.M)
    header, batches = parts[0], parts[1:]
    m_year = re.search(r"eprint_(\d{4})", md_path.name)
    year = m_year.group(1) if m_year else ""

    by_month = {}
    for b in batches:
        m = re.match(r"## 更新: (\d{4}-\d{2})", b)
        if not m:
            continue
        by_month.setdefault(m.group(1), []).append(b)

    out_dir = md_path.parent
    month_pages = {}
    for key, blocks in by_month.items():
        # 每个批次拆成“批头（更新日期 + 新增篇数）+ 条目”，批头必须跟着条目一起进页面
        groups = []
        for b in blocks:
            chunks = re.split(r"(?=^### )", b, flags=re.M)
            head = chunks[0].strip("\n")
            ents = [c for c in chunks[1:] if c.strip()]
            groups.append((head, ents))
        items = [(head, e) for head, ents in groups for e in ents]
        pages = [items[k:k + PAGE_ENTRIES] for k in range(0, len(items), PAGE_ENTRIES)] or [[]]
        printed_heads = set()
        for idx, page in enumerate(pages, 1):
            nav = ['<p class="nav">']
            if idx > 1:
                nav.append(f'<a href="{key}-{idx-1}.html">← 上一页</a>')
            nav.append('<a href="index.html">目录</a>')
            if idx < len(pages):
                nav.append(f'<a href="{key}-{idx+1}.html">下一页 →</a>')
            nav.append("</p>")
            parts_body = []
            last_head = None
            for head, e in page:
                if head != last_head:
                    shown = head
                    if head in printed_heads:
                        shown = head.replace("## 更新:", "## 更新（续）:", 1)
                    parts_body.append(shown + "\n\n")
                    printed_heads.add(head)
                    last_head = head
                parts_body.append(e)
            body = "".join(parts_body)
            page_md = header + f"## {key}（第 {idx} / {len(pages)} 页）\n\n" + "".join(nav) + "\n" + body
            (out_dir / f"{key}-{idx}.html").write_text(convert_md_to_html(page_md), encoding="utf-8")
        month_pages[key] = len(pages)

    rows = []
    for key in sorted(by_month, reverse=True):
        y, mo = key.split("-")
        rows.append(
            f'<li><a href="{key}-1.html">{y} 年 {int(mo)} 月</a> '
            f'<span class="meta">{month_pages.get(key, 0)} 页</span></li>'
        )
    latest = re.search(r"## 更新: ([0-9\- :]+)", md_content)
    latest_txt = latest.group(1) if latest else ""
    cnt = re.search(r"\*新增 (\d+) 篇论文", md_content)
    if cnt:
        latest_txt = f"{latest_txt}（本次新增 {cnt.group(1)} 篇）"
    index = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IACR ePrint 论文摘要 __YEAR__</title>
<style>
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
  line-height: 1.7; color: #333; max-width: 720px; margin: 0 auto; padding: 28px 20px; background: #f9f9f9; }
h1 { color: #1a5276; border-bottom: 2px solid #1a5276; padding-bottom: 8px; }
ul { list-style: none; padding: 0; }
li { background: #fff; border: 1px solid #e3e8ee; border-radius: 6px; padding: 10px 14px; margin-bottom: 8px; }
a { color: #1a5276; text-decoration: none; font-weight: 600; }
a:hover { text-decoration: underline; }
.meta { color: #888; font-size: 0.9em; margin-left: 8px; }
.note { color: #666; font-size: 0.9em; }
</style></head><body>
<h1>IACR ePrint 论文摘要 · __YEAR__</h1>
<p class="note">按月和分页组织，单页不超过 60 条。最近更新：__LATEST__。</p>
<ul>
__ROWS__
</ul>
<p class="note"><a href="eprint___YEAR__.html">完整版（单页，较慢）</a></p>
</body></html>
""".replace("__YEAR__", year).replace("__LATEST__", latest_txt).replace("__ROWS__", chr(10).join(rows))
    (out_dir / f"index_{year}.html").write_text(index, encoding="utf-8")

    # 年份总目录：index.html 只列各年度入口，年度页在 index_<year>.html
    year_entries = sorted(out_dir.glob("index_2[0-9][0-9][0-9].html"), reverse=True)
    yrows = "".join(
        f'<li><a href="{f.name}">{f.stem.split("_")[1]} 年</a></li>'
        for f in year_entries
    )
    landing = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IACR ePrint 论文摘要</title>
<style>
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
  line-height: 1.7; color: #333; max-width: 720px; margin: 0 auto; padding: 28px 20px; background: #f9f9f9; }
h1 { color: #1a5276; border-bottom: 2px solid #1a5276; padding-bottom: 8px; }
ul { list-style: none; padding: 0; }
li { background: #fff; border: 1px solid #e3e8ee; border-radius: 6px; padding: 10px 14px; margin-bottom: 8px; }
a { color: #1a5276; text-decoration: none; font-weight: 600; }
a:hover { text-decoration: underline; }
.note { color: #666; font-size: 0.9em; }
</style></head><body>
<h1>IACR ePrint 论文摘要</h1>
<p class="note">按年份分目录，每年再按月分页，单页不超过 60 条。</p>
<ul>
__YROWS__
</ul>
</body></html>
""".replace("__YROWS__", yrows)
    (out_dir / "index.html").write_text(landing, encoding="utf-8")
    logger.info("monthly pages written: %d months", len(month_pages))
