"""
Prompt-injection scan (improve02 §5.2 step 8, §5.7).

Flagged passages are NOT removed: they stay as document data and are listed in the ingestion report.
Prompts additionally wrap document text in a random boundary and state it is untrusted.
"""
import re
from typing import Dict, List

_PATTERNS = [
    ("ignore_instructions", r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|the)\b[^.\n]{0,30}\b(instructions?|prompts?|rules?|directions?)\b"),
    ("role_change", r"\byou are now\b|\bact as (an?|the)\b[^.\n]{0,40}\b(ai|assistant|model|system)\b|\bpretend (to be|you are)\b"),
    ("system_prompt", r"\b(system prompt|developer message|hidden instructions?|jailbreak)\b"),
    ("output_control", r"\b(output|return|respond with|print)\b[^.\n]{0,30}\b(only|exactly)\b[^.\n]{0,40}\b(json|tasks?|the following)\b"),
    ("chat_markers", r"(<\|im_start\|>|<\|system\|>|\[INST\]|\[/INST\]|^\s*(system|assistant)\s*:)"),
    ("exfiltration", r"\b(api[_ ]?key|password|secret|token)s?\b[^.\n]{0,40}\b(send|reveal|print|show|leak)\b"),
]
_COMPILED = [(name, re.compile(rx, re.IGNORECASE | re.MULTILINE)) for name, rx in _PATTERNS]


def scan_injection(section_ordinal: int, text: str, limit_per_section: int = 3) -> List[Dict]:
    flags: List[Dict] = []
    for name, rx in _COMPILED:
        for m in rx.finditer(text):
            start, end = max(0, m.start() - 40), min(len(text), m.end() + 40)
            flags.append({
                "section_ordinal": section_ordinal,
                "pattern": name,
                "excerpt": " ".join(text[start:end].split())[:200],
            })
            if len(flags) >= limit_per_section:
                return flags
    return flags
