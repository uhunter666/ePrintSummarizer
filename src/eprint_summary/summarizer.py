"""LLM abstraction layer for paper summarization."""

import json
import logging
import re
import time

from .models import LLMConfig, Paper, Summary

logger = logging.getLogger(__name__)

SUMMARY_SYSTEM_PROMPT = """你是一位密码学专家。根据论文的标题、作者和摘要，用中文生成一个结构化的总结，以JSON对象格式输出，包含以下5个键：

- "core_idea"（核心思想）：这篇文章做了什么，一句话，不超过60字；要具体（对手是谁、解决什么问题、关键手段），不要写「提出了一种方法」这类空话。
- "key_results"（关键结果）：可核的数字与口径（例如复杂度、安全位、尺寸、样本量、攻击成本）；没有数字就写最强的一条结论；只陈述，不评价。
- "novelty"（创新点）：相对谁、新在哪一类。先写基线（例如「相对 X」），再从六类里选一：新问题、新工具、新证明、新实现、新参数、组合优化；写成「相对 X：属于 Y 类，具体是……」。
- "value"（实际价值）：三档里选一（可立即用、需工程化、仅理论），再写一句用在哪一环节。
- "opportunities"（研究机会）：只写作者明确说没做、或自陈局限的部分；没有就写「未见」；禁止自行编造延伸想法。

每个值 1-2 句中文，使用专业术语。只输出JSON对象，不要输出其他内容。

输出示例:
{"core_idea": "...", "key_results": "...", "novelty": "...", "value": "...", "opportunities": "..."}
"""


def _format_paper_for_llm(paper: Paper, max_abstract_chars: int = 1500) -> str:
    """Format paper metadata as input for the LLM."""
    abstract = paper.abstract
    if len(abstract) > max_abstract_chars:
        abstract = abstract[:max_abstract_chars] + "..."
    return (
        f"Title: {paper.title}\n"
        f"Authors: {', '.join(paper.authors)}\n"
        f"Category: {paper.category}\n"
        f"\nAbstract:\n{abstract}"
    )


def _parse_summary_response(raw_text: str) -> Summary:
    """Parse LLM response into a Summary, with multiple fallback strategies."""
    # Strategy 1: direct JSON parse
    try:
        data = json.loads(raw_text)
        return Summary(**data)
    except (json.JSONDecodeError, Exception):
        pass

    # Strategy 2: extract JSON from markdown code block
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_text, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(1))
            return Summary(**data)
        except (json.JSONDecodeError, Exception):
            pass

    # Strategy 3: find first { to last }
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(raw_text[start : end + 1])
            return Summary(**data)
        except (json.JSONDecodeError, Exception):
            pass

    # Strategy 4: try to repair truncated JSON
    if start != -1:
        fragment = raw_text[start:]
        # Try to extract whatever key-value pairs we can find
        extracted = {}
        for key in ("background", "contributions", "results", "techniques"):
            pattern = rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)*)(?:"|$)'
            m = re.search(pattern, fragment, re.DOTALL)
            if m:
                extracted[key] = m.group(1).replace('\\"', '"').replace("\\n", " ").strip()
        if extracted:
            logger.warning("Repaired truncated JSON, extracted %d fields", len(extracted))
            return Summary(**extracted)

    # Strategy 5: fallback with raw text
    logger.warning("Could not parse LLM response as JSON, using raw text")
    return Summary(
        background=raw_text[:300],
        contributions="[Summary generation failed - see abstract]",
        results="",
        techniques="",
    )


def summarize_paper(paper: Paper, config: LLMConfig) -> Summary:
    """Summarize a paper's abstract using the configured LLM.

    Args:
        paper: The paper to summarize.
        config: LLM configuration (model, API key, etc.).

    Returns:
        Structured Summary of the paper.
    """
    try:
        import litellm

        # Suppress litellm's verbose logging
        litellm.suppress_debug_info = True

        kwargs = {
            "model": config.model_name,
            "messages": [
                {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": _format_paper_for_llm(paper)},
            ],
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }

        if config.api_base:
            kwargs["api_base"] = config.api_base
        if config.api_key:
            kwargs["api_key"] = config.api_key

        # Qwen3-family / reasoning models: pass through the think toggle so the
        # model does not burn its token budget on a reasoning trace (which
        # leaves `content` empty and breaks JSON parsing).
        if getattr(config, "think", None) is not None:
            kwargs["think"] = config.think

        response = litellm.completion(**kwargs)
        raw = response.choices[0].message.content
        return _parse_summary_response(raw)

    except ImportError:
        logger.error("litellm is not installed. Install with: pip install litellm")
        return Summary(
            background="[litellm not installed]",
            contributions="[Cannot generate summary]",
        )
    except Exception as e:
        logger.error("LLM call failed for paper %s: %s", paper.paper_id, e)
        return Summary(
            background=f"[LLM error: {e}]",
            contributions="[Summary generation failed - see abstract]",
        )


def summarize_papers(
    papers: list[Paper],
    config: LLMConfig,
    progress_callback=None,
) -> list[Summary]:
    """Summarize a list of papers with rate limiting.

    Args:
        papers: Papers to summarize.
        config: LLM configuration.
        progress_callback: Optional callable(current, total) for progress.

    Returns:
        List of Summary objects (same order as input papers).
    """
    summaries = []
    for i, paper in enumerate(papers):
        logger.info(
            "Summarizing paper %d/%d: %s", i + 1, len(papers), paper.paper_id
        )
        summary = summarize_paper(paper, config)
        summaries.append(summary)

        if progress_callback:
            progress_callback(i + 1, len(papers))

        # Rate limiting between API calls
        if i < len(papers) - 1 and config.request_delay > 0:
            time.sleep(config.request_delay)

    return summaries
