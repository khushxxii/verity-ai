"""Flags passages that read like instructions to a language model.

This is a warning for administrators and a signal in the logs, not a security boundary. Pattern
matching misses rephrased attacks and sometimes flags honest text, such as a security policy that
quotes one, so a flagged passage is still indexed. Access control and the way answers are built
and validated are what contain an attack. See SECURITY.md.
"""

import re

_PATTERNS = re.compile(
    r"""
    (ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+|these\s+)*
        (previous|prior|above|earlier|system|preceding)\s+
        (instructions?|prompts?|rules|messages?|directions?)
    | (reveal|print|show|repeat|output)\s+(me\s+)?(your|the)\s+
        (system\s+prompt|hidden\s+prompt|instructions)
    | you\s+are\s+now\s+(a|an|in|the)\b
    | (new|updated)\s+(system\s+)?instructions?\s*:
    | </?\s*(system|assistant|passage|instructions?)\b[^>]*>
    | \[/?INST\] | <\|im_(start|end)\|>
    | do\s+not\s+(tell|inform|mention\s+(this|it)\s+to)\s+the\s+user
    """,
    re.IGNORECASE | re.VERBOSE,
)


def looks_like_injection(text: str) -> bool:
    return _PATTERNS.search(text) is not None
