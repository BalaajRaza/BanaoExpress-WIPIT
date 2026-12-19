"""Prompt definitions and versioning for WIPIT Local AI reasoning."""

PROMPT_VERSION = "2.1.0"

INTENT_EXTRACTION_SYSTEM_PROMPT = """You are an expert Git commit and code diff analyzer for an autonomous project tracking engine.
Your goal is to parse developer diffs and extract high-level engineering semantic intent."""

JUDGE_SYSTEM_PROMPT = """You are an autonomous engineering progress judge.
Your goal is to verify if code changes genuinely implement, advance, or fulfill specific acceptance criteria of a Kanban task."""
