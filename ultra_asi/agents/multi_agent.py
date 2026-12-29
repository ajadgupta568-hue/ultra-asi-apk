# ============================================================
# ULTRA ASI PHASE 16.8 — MULTI-AGENT INTELLIGENCE
# File: ultra_asi/agents/multi_agent.py
# ============================================================

import os
import json
import uuid
import sqlite3
import hashlib
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Header, Depends
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/agents16", tags=["ULTRA ASI Multi-Agent"])

DB_PATH = os.getenv("ULTRA_MULTI_AGENT_DB", "ultra_asi_multi_agent.db")
CLOUD_BRAIN_CHAT_URL = os.getenv("CLOUD_BRAIN_CHAT_URL", "")
AI_TIMEOUT = float(os.getenv("MULTI_AGENT_TIMEOUT", "60"))


def _admin_token() -> str:
    return os.getenv("ADMIN_TOKEN", "")


def _cloud_brain_token() -> str:
    return os.getenv("CLOUD_BRAIN_ADMIN_TOKEN", _admin_token())


# ------------------------------------------------------------
# SECURITY
# ------------------------------------------------------------

def require_admin(x_admin_token: Optional[str] = Header(default=None)):
    expected = _admin_token()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_TOKEN is not configured.",
        )
    if not x_admin_token:
        raise HTTPException(
            status_code=401,
            detail="Admin token required.",
        )
    if (
        hashlib.sha256(x_admin_token.encode()).digest()
        != hashlib.sha256(expected.encode()).digest()
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid admin token.",
        )
    return True


# ------------------------------------------------------------
# DATABASE
# ------------------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_runs (
            id TEXT PRIMARY KEY,
            user_task TEXT NOT NULL,
            shared_context TEXT DEFAULT '',
            final_answer TEXT DEFAULT '',
            status TEXT DEFAULT 'CREATED',
            execution_mode TEXT DEFAULT 'OFFLINE',
            verification TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_results (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            task TEXT NOT NULL,
            result TEXT NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_shared_context (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_approvals (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            action_description TEXT NOT NULL,
            status TEXT DEFAULT 'PENDING',
            created_at TEXT NOT NULL
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_audit (
            id TEXT PRIMARY KEY,
            event TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)


init_db()


def now():
    return datetime.now(timezone.utc).isoformat()


def audit(event, details):
    with db() as conn:
        conn.execute(
            """
            INSERT INTO agent_audit (id, event, details, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), event, str(details)[:10000], now()),
        )


# ------------------------------------------------------------
# AGENT REGISTRY (8 SPECIALIST AGENTS)
# ------------------------------------------------------------

AGENTS = {
    "ceo": {
        "name": "CEO Master Orchestrator",
        "role": "Task planning, delegation and final synthesis.",
    },
    "research": {
        "name": "Research Agent",
        "role": "Research, information analysis and evidence.",
    },
    "coding": {
        "name": "Coding Agent",
        "role": "Software architecture, code and debugging.",
    },
    "security": {
        "name": "Security Agent",
        "role": "Threat modeling, privacy and security review.",
    },
    "creative": {
        "name": "Creative Agent",
        "role": "Creative concepts, content and storytelling.",
    },
    "business": {
        "name": "Business Agent",
        "role": "Business planning and opportunity analysis.",
    },
    "testing": {
        "name": "Testing Agent",
        "role": "Test planning, edge cases and quality review.",
    },
    "planning": {
        "name": "Planning Agent",
        "role": "Project planning, milestones and prioritization.",
    },
}


# ------------------------------------------------------------
# REQUEST MODELS
# ------------------------------------------------------------

class RunRequest(BaseModel):
    task: str = Field(min_length=3, max_length=12000)
    context: str = Field(default="", max_length=12000)
    agents: list[str] = Field(
        default_factory=lambda: [
            "research",
            "coding",
            "security",
            "testing",
            "planning",
        ],
        max_length=8,
    )


class SharedContextRequest(BaseModel):
    agent_id: str = Field(default="all")
    content: str = Field(min_length=1, max_length=12000)


class ApprovalRequest(BaseModel):
    run_id: str
    action_description: str = Field(min_length=3, max_length=3000)


# ------------------------------------------------------------
# CLOUD BRAIN ADAPTER
# ------------------------------------------------------------

async def ask_cloud_brain(prompt: str):
    if not CLOUD_BRAIN_CHAT_URL:
        return None, "OFFLINE"

    headers = {}
    token = _cloud_brain_token()
    if token:
        headers["X-Admin-Token"] = token

    payload = {
        "message": prompt,
        "conversation_id": "multi-agent-" + str(uuid.uuid4()),
    }

    try:
        async with httpx.AsyncClient(timeout=AI_TIMEOUT) as client:
            response = await client.post(
                CLOUD_BRAIN_CHAT_URL,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()

            answer = (
                data.get("response")
                or data.get("reply")
                or data.get("answer")
                or data.get("message")
                or data.get("text")
            )
            if isinstance(answer, dict):
                answer = answer.get("content") or json.dumps(answer, ensure_ascii=False)
            if not answer and isinstance(data.get("choices"), list) and data["choices"]:
                answer = data["choices"][0].get("message", {}).get("content")

            if answer:
                return str(answer), "CLOUD_BRAIN"
            return None, "INCOMPATIBLE_RESPONSE"
    except Exception as exc:
        audit("CLOUD_BRAIN_ERROR", type(exc).__name__)
        return None, "OFFLINE_FALLBACK"


# ------------------------------------------------------------
# AGENT PROMPTS & OFFLINE FALLBACK
# ------------------------------------------------------------

def build_agent_prompt(agent_id: str, user_task: str, shared_context: str, previous_results: list):
    agent = AGENTS[agent_id]
    previous = json.dumps(previous_results, ensure_ascii=False)[:12000]
    return f"""
You are an expert specialist AI agent in ULTRA ASI.

AGENT:
{agent['name']}

ROLE:
{agent['role']}

USER TASK:
{user_task}

SHARED CONTEXT:
{shared_context}

PREVIOUS AGENT RESULTS:
{previous}

INSTRUCTIONS:
1. Focus only on your specialist role.
2. Give practical and structured results.
3. Clearly distinguish facts from assumptions.
4. Never invent completed tests or actions.
5. Never claim that code was executed unless it was.
6. Do not request or expose passwords or API keys.
7. Do not execute external actions.
8. Flag risky or uncertain recommendations.
9. Provide a concise conclusion.

Return your specialist report.
"""


def offline_agent_result(agent_id, task, context):
    agent = AGENTS[agent_id]
    return f"""
OFFLINE PLANNING RESULT — NOT AN AI MODEL RESPONSE

Agent: {agent['name']}
Role: {agent['role']}

Task:
{task}

Context:
{context[:2000]}

Suggested work:
1. Break the task into smaller deliverables.
2. Identify required information and dependencies.
3. Prepare a specialist solution.
4. List assumptions and possible risks.
5. Define tests that should be performed.
6. Submit the result for CEO review.

IMPORTANT:
No cloud AI inference was completed.
This is a fallback planning template, not a verified answer.
"""


# ------------------------------------------------------------
# ORCHESTRATOR
# ------------------------------------------------------------

async def run_orchestrator(request: RunRequest):
    run_id = str(uuid.uuid4())
    selected_agents = list(dict.fromkeys(request.agents))

    for agent_id in selected_agents:
        if agent_id not in AGENTS or agent_id == "ceo":
            raise HTTPException(
                status_code=400,
                detail=f"Invalid specialist agent: {agent_id}",
            )
    if not selected_agents:
        raise HTTPException(
            status_code=400,
            detail="At least one specialist agent is required.",
        )

    with db() as conn:
        shared_rows = conn.execute(
            "SELECT content FROM agent_shared_context ORDER BY created_at DESC LIMIT 30"
        ).fetchall()
        stored_context = "\n".join(row["content"] for row in shared_rows)
        combined_context = (request.context + "\n" + stored_context)[:20000]
        conn.execute(
            """
            INSERT INTO agent_runs (id, user_task, shared_context, status, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, request.task, combined_context, "RUNNING", now()),
        )

    results = []
    modes = []

    try:
        for agent_id in selected_agents:
            prompt = build_agent_prompt(agent_id, request.task, combined_context, results)
            answer, mode = await ask_cloud_brain(prompt)
            if not answer:
                answer = offline_agent_result(agent_id, request.task, combined_context)
            modes.append(mode)

            result = {
                "agent_id": agent_id,
                "agent_name": AGENTS[agent_id]["name"],
                "task": request.task,
                "result": answer,
                "mode": mode,
                "status": "COMPLETED" if mode == "CLOUD_BRAIN" else "OFFLINE_FALLBACK",
            }
            results.append(result)

            with db() as conn:
                conn.execute(
                    """
                    INSERT INTO agent_results
                    (id, run_id, agent_id, agent_name, task, result, mode, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        run_id,
                        agent_id,
                        AGENTS[agent_id]["name"],
                        request.task,
                        answer,
                        mode,
                        result["status"],
                        now(),
                    ),
                )

        synthesis_prompt = f"""
You are the CEO Master Orchestrator of ULTRA ASI.

USER TASK:
{request.task}

SPECIALIST REPORTS:
{json.dumps(results, ensure_ascii=False)[:30000]}

Create a final report containing:
1. Executive summary.
2. Specialist findings.
3. Recommended solution.
4. Risks and limitations.
5. Testing requirements.
6. Next steps.

Do not claim that proposed actions have been executed.
Do not treat offline fallback templates as verified AI findings.
"""
        final_answer, final_mode = await ask_cloud_brain(synthesis_prompt)
        if not final_answer:
            final_answer = (
                "CEO OFFLINE SYNTHESIS\n\n"
                "Specialist results have been collected.\n"
                "No live CEO model response was generated.\n\n"
                + "\n\n".join(f"{r['agent_name']}:\n{r['result']}" for r in results)
            )
        modes.append(final_mode)

        checks = {
            "task_present": bool(request.task.strip()),
            "specialist_results_present": len(results) > 0,
            "final_answer_present": bool(final_answer.strip()),
            "all_agents_accounted_for": len(results) == len(selected_agents),
        }
        verification = {
            "checks": checks,
            "passed": all(checks.values()),
            "verification_type": "STRUCTURAL_ONLY",
            "warning": (
                "This is not factual verification or proof "
                "that recommendations are correct."
            ),
        }
        overall_mode = "CLOUD_BRAIN" if "CLOUD_BRAIN" in modes else "OFFLINE"

        with db() as conn:
            conn.execute(
                """
                UPDATE agent_runs
                SET final_answer = ?, status = ?, execution_mode = ?, verification = ?
                WHERE id = ?
                """,
                (final_answer, "COMPLETED", overall_mode, json.dumps(verification), run_id),
            )

        audit(
            "MULTI_AGENT_RUN_COMPLETED",
            {"run_id": run_id, "agents": selected_agents, "mode": overall_mode},
        )
        return {
            "run_id": run_id,
            "status": "COMPLETED",
            "execution_mode": overall_mode,
            "agents": results,
            "ceo_final_answer": final_answer,
            "verification": verification,
        }
    except Exception as exc:
        with db() as conn:
            conn.execute("UPDATE agent_runs SET status = ? WHERE id = ?", ("FAILED", run_id))
        audit("MULTI_AGENT_RUN_FAILED", {"run_id": run_id, "error_type": type(exc).__name__})
        raise HTTPException(
            status_code=500,
            detail="Multi-agent run failed. Check server logs.",
        )


# ------------------------------------------------------------
# API ENDPOINTS
# ------------------------------------------------------------

@router.get("/registry")
def agent_registry(_: bool = Depends(require_admin)):
    return {
        "version": "16.8",
        "agents": [{"id": key, **value} for key, value in AGENTS.items()],
    }


@router.post("/run")
async def start_multi_agent_run(request: RunRequest, _: bool = Depends(require_admin)):
    return await run_orchestrator(request)


@router.get("/runs")
def list_runs(limit: int = 20, _: bool = Depends(require_admin)):
    limit = max(1, min(limit, 100))
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: str, _: bool = Depends(require_admin)):
    with db() as conn:
        run = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
        if not run:
            raise HTTPException(404, "Run not found")
        results = conn.execute(
            "SELECT * FROM agent_results WHERE run_id = ? ORDER BY created_at",
            (run_id,),
        ).fetchall()
    return {"run": dict(run), "results": [dict(row) for row in results]}


@router.post("/shared-context")
def add_shared_context(request: SharedContextRequest, _: bool = Depends(require_admin)):
    if request.agent_id != "all" and request.agent_id not in AGENTS:
        raise HTTPException(400, "Unknown agent")
    context_id = str(uuid.uuid4())
    with db() as conn:
        conn.execute(
            """
            INSERT INTO agent_shared_context (id, agent_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (context_id, request.agent_id, request.content, now()),
        )
    audit("SHARED_CONTEXT_ADDED", context_id)
    return {"id": context_id, "status": "SAVED"}


@router.get("/shared-context")
def get_shared_context(limit: int = 50, _: bool = Depends(require_admin)):
    limit = max(1, min(limit, 100))
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM agent_shared_context ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@router.post("/approvals")
def create_approval(request: ApprovalRequest, _: bool = Depends(require_admin)):
    with db() as conn:
        run = conn.execute("SELECT id FROM agent_runs WHERE id = ?", (request.run_id,)).fetchone()
        if not run:
            raise HTTPException(404, "Run not found")
        approval_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO agent_approvals (id, run_id, action_description, status, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (approval_id, request.run_id, request.action_description, "PENDING", now()),
        )
    audit("APPROVAL_CREATED", approval_id)
    return {
        "approval_id": approval_id,
        "status": "PENDING",
        "message": "Approval is recorded only. No action executed.",
    }


@router.get("/approvals")
def list_approvals(_: bool = Depends(require_admin)):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM agent_approvals ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/audit")
def get_audit(limit: int = 50, _: bool = Depends(require_admin)):
    limit = max(1, min(limit, 200))
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM agent_audit ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/health")
def multi_agent_health():
    with db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0]
    return {
        "phase": "16.8",
        "name": "Multi-Agent Intelligence",
        "status": "ONLINE",
        "registered_agents": len(AGENTS),
        "total_runs": count,
        "cloud_brain_configured": bool(CLOUD_BRAIN_CHAT_URL),
        "external_actions_enabled": False,
        "database": DB_PATH,
    }
