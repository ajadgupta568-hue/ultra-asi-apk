"""ULTRA ASI V1.0 — Multi-Agent Registry (9 Core Agents)."""

from __future__ import annotations

AGENTS = [
    {"id": "master", "name": "Master Agent", "description": "Coordinates the entire platform."},
    {"id": "research", "name": "Research Agent", "description": "Researches information from approved sources."},
    {"id": "coding", "name": "Coding Agent", "description": "Writes and tests code safely."},
    {"id": "planning", "name": "Planning Agent", "description": "Creates structured project plans."},
    {"id": "analysis", "name": "Analysis Agent", "description": "Analyzes data and documents."},
    {"id": "writing", "name": "Writing Agent", "description": "Creates documents and content."},
    {"id": "security", "name": "Security Agent", "description": "Checks risks and permissions."},
    {"id": "automation", "name": "Automation Agent", "description": "Manages approved automation tasks."},
    {"id": "learning", "name": "Learning Agent", "description": "Evaluates knowledge and improvement proposals."},
]


def list_agents() -> list[dict]:
    return AGENTS


def select_agent_for_text(text: str) -> str:
    t = text.lower()
    if any(k in t for k in ("code", "bug", "python", "api", "fastapi")):
        return "coding"
    if any(k in t for k in ("security", "risk", "token", "auth", "permission")):
        return "security"
    if any(k in t for k in ("plan", "roadmap", "step", "schedule")):
        return "planning"
    if any(k in t for k in ("research", "search", "find", "compare")):
        return "research"
    if any(k in t for k in ("write", "draft", "doc", "summary")):
        return "writing"
    return "master"
