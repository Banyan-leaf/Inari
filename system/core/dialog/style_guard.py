#!/usr/bin/env python3
# Inari · 去 AI 味的确定性检测与尾部清理
# 文件：system/core/dialog/style_guard.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, re
# 联动：被 tests.unit.test_style_guard, units.ChatUnit.service, units.LlmUnit.service 导入
# 层级：L1 — 协议无关内核
"""去 AI 味的确定性检测与尾部清理。

模型不读取源码注释；本模块是输出侧兜底，不替代系统提示词。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

STYLE_REWRITE_PROMPT = """你是中文文风编辑。只调整表达，不新增事实、结论、数字、称呼、人格或行动建议。

必须删除：
- “不是……而是……”“并非……而是……”等模板化对比句式
- “不仅……而且……”“首先……其次……最后”等机械排比
- “值得一提的是”“总而言之”“综上所述”“希望对你有帮助”等套话
- 回复末尾的主动追问、邀请继续对话、服务式客套

保持原意、信息量、必要的问题澄清和人物的自然语气。不要解释修改过程，只输出编辑后的正文。"""



# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class StyleGuardResult:
    """StyleGuardResult：去 AI 味的确定性检测与尾部清理。"""
    text: str
    flags: tuple[str, ...]
    changed: bool = False
    needs_rewrite: bool = False


class StyleGuard:
    """StyleGuard：去 AI 味的确定性检测与尾部清理。"""
    _contrast_re = re.compile(
        r"(?:不是|并非)[^。！？!?\n]{0,40}?(?:而是|，是|，反倒是)"
    )
    _filler_re = re.compile(
        r"(?:值得一提的是|总而言之|综上所述|希望对你有帮助|希望(?:这|它)?(?:能)?帮到?你|"
        r"如果你需要|如需继续|需要我|要不要我|还有什么(?:可以|需要)|您还需要)"
    )
    _first_second_re = re.compile(r"首先[^。！？\n]*[。；;，,][^\n]*其次", re.S)
    _markdown_re = re.compile(r"(?m)^\s*(?:#{1,6}\s+|\*\*|[-*]\s+)")
    _generic_ending_re = re.compile(
        r"^(?:希望(?:这|它)?(?:能)?帮到?你|希望对你有帮助|"
        r"如有需要[^。！？!?]*|如需[^。！？!?]*|祝你[^。！？!?]*|祝您[^。！？!?]*|"
        r"欢迎随时[^。！？!?]*)[。！!]?$"
    )
    _follow_up_start_re = re.compile(
        r"^(?:如果|若|需要|要不要|请问|您还|您是否|是否|还想|要我|需要我|"
        r"我可以|有何|有什么|你还|您需要)"
    )
    _follow_up_phrase_re = re.compile(
        r"(?:需要我|要不要我|如果你需要|如需|需要的话|请告诉我|你可以告诉我|您也可以)"
    )

    def clean(self, text: str) -> StyleGuardResult:
        """clean：实现去 AI 味的确定性检测与尾部清理对应逻辑。

        Args:
            text: 文本内容。（str）

        Returns:
            StyleGuardResult。
        """
        original = text.strip()
        if not original:
            return StyleGuardResult("", (), False, False)
        flags = list(self.detect(original))
        cleaned = re.sub(
            r"(?m)^(\s*)(?:值得一提的是|总而言之|综上所述)[，,：:]\s*",
            r"\1",
            original,
        )
        tail_kind = self._tail_kind(original)
        cleaned, removed_tail = self._strip_trailing(cleaned)
        if removed_tail and tail_kind:
            flags.append(tail_kind)
        if not cleaned.strip():
            return StyleGuardResult(
                original,
                tuple(dict.fromkeys(flags)),
                False,
                any(
                    flag
                    in {
                        "contrast_pattern",
                        "first_second_last",
                        "filler_phrase",
                        "markdown_formatting",
                    }
                    for flag in flags
                ),
            )
        flags = list(dict.fromkeys(flags))
        rewrite_flags = {
            "contrast_pattern",
            "first_second_last",
            "filler_phrase",
            "markdown_formatting",
        }
        remaining = self.detect(cleaned)
        return StyleGuardResult(
            cleaned.strip(),
            tuple(flags),
            cleaned.strip() != original,
            any(flag in rewrite_flags for flag in remaining),
        )

    def detect(self, text: str) -> tuple[str, ...]:
        """detect：实现去 AI 味的确定性检测与尾部清理对应逻辑。

        Args:
            text: 文本内容。（str）

        Returns:
            tuple[str, ...]。
        """
        flags: list[str] = []
        if self._contrast_re.search(text):
            flags.append("contrast_pattern")
        if self._filler_re.search(text):
            flags.append("filler_phrase")
        if self._first_second_re.search(text):
            flags.append("first_second_last")
        if self._markdown_re.search(text):
            flags.append("markdown_formatting")
        return tuple(flags)

    def _looks_like_follow_up(self, sentence: str) -> bool:
        """_looks_like_follow_up：去 AI 味的确定性检测与尾部清理的内部辅助操作。

        Args:
            sentence: 参数。（str）

        Returns:
            bool。
        """
        value = sentence.strip()
        if not value or re.search(r"[？?]\s*$", value) is None:
            return False
        return bool(
            self._follow_up_start_re.match(value)
            or self._follow_up_phrase_re.search(value)
        )

    def _looks_like_generic_ending(self, sentence: str) -> bool:
        """_looks_like_generic_ending：去 AI 味的确定性检测与尾部清理的内部辅助操作。

        Args:
            sentence: 参数。（str）

        Returns:
            bool。
        """
        value = sentence.strip()
        return bool(value and self._generic_ending_re.match(value))

    def _tail_kind(self, text: str) -> str | None:
        """_tail_kind：去 AI 味的确定性检测与尾部清理的内部辅助操作。

        Args:
            text: 文本内容。（str）

        Returns:
            str | None。
        """
        paragraphs = re.split(r"\n\s*\n", text)
        last = paragraphs[-1].strip() if paragraphs else text.strip()
        if len(paragraphs) > 1:
            if self._looks_like_generic_ending(last):
                return "generic_ending"
            if self._looks_like_follow_up(last):
                return "trailing_follow_up"
        sentences = [part.strip() for part in re.split(r"(?<=[。！？!?])", text) if part.strip()]
        if len(sentences) > 1:
            last_sentence = sentences[-1]
            if self._looks_like_generic_ending(last_sentence):
                return "generic_ending"
            if self._looks_like_follow_up(last_sentence):
                return "trailing_follow_up"
        return None

    def _strip_trailing(self, text: str) -> tuple[str, bool]:
        """_strip_trailing：去 AI 味的确定性检测与尾部清理的内部辅助操作。

        Args:
            text: 文本内容。（str）

        Returns:
            tuple[str, bool]。
        """
        paragraphs = re.split(r"\n\s*\n", text)
        if len(paragraphs) > 1:
            last = paragraphs[-1].strip()
            if self._looks_like_follow_up(last) or self._looks_like_generic_ending(last):
                kept = "\n\n".join(paragraphs[:-1]).strip()
                if kept:
                    return kept, True
        sentences = [part.strip() for part in re.split(r"(?<=[。！？!?])", text) if part.strip()]
        if len(sentences) > 1:
            last = sentences[-1]
            if self._looks_like_follow_up(last) or self._looks_like_generic_ending(last):
                return "".join(sentences[:-1]).strip(), True
        return text, False
