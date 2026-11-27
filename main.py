import os
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Optional

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from java_runner import run_java_code
from models import DiagnosisOutput, VisualDiagram, diagnose_bug, evaluate_attempt

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="BugBack", version="2.1.0")

# In-memory session store keeps level2_nudge, official_fix_*, and practice_problem_*
# strictly server-side until the student submits an attempt in Step 3.
MAX_SESSIONS = 500
SESSIONS: OrderedDict[str, dict] = OrderedDict()


class JavaRunRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=15000)
    stdin: str = Field(default="", max_length=4000)
    cli_args: str = Field(default="", max_length=1000)


class JavaRunResponse(BaseModel):
    available: bool
    compiled: bool
    succeeded: bool
    stage: str
    exit_code: Optional[int] = None
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


class DiagnoseRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=15000)
    error_message: str = Field(default="", max_length=5000)
    stdin: str = Field(default="", max_length=4000)
    cli_args: str = Field(default="", max_length=1000)


class DiagnoseResponse(BaseModel):
    session_id: str
    concept_tag: str
    concept_summary: str
    visual_diagram: VisualDiagram
    guiding_question: str


class AttemptRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    student_attempt: str = Field(..., min_length=1, max_length=15000)
    stdin: str = Field(default="", max_length=4000)
    cli_args: str = Field(default="", max_length=1000)


class AttemptResponse(BaseModel):
    resolved: bool
    attempts: int
    score: float
    confidence: float
    feedback: str
    what_worked: str
    execution: JavaRunResponse
    level2_nudge: Optional[str] = None
    original_code: Optional[str] = None
    official_fix_code: Optional[str] = None
    official_fix_explanation: Optional[str] = None
    practice_problem_title: Optional[str] = None
    practice_problem_prompt: Optional[str] = None
    practice_problem_starter_code: Optional[str] = None


class RevealRequest(BaseModel):
    session_id: str = Field(..., min_length=1)


class RevealResponse(BaseModel):
    original_code: str
    official_fix_code: str
    official_fix_explanation: str
    practice_problem_title: str
    practice_problem_prompt: str
    practice_problem_starter_code: str


def _store_session(session_id: str, payload: dict) -> None:
    SESSIONS[session_id] = payload
    SESSIONS.move_to_end(session_id)
    while len(SESSIONS) > MAX_SESSIONS:
        SESSIONS.popitem(last=False)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "bugback"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/run-java", response_model=JavaRunResponse)
def api_run_java(req: JavaRunRequest) -> JavaRunResponse:
    if not req.code.strip():
        raise HTTPException(status_code=400, detail="Please enter Java code to run.")
    result = run_java_code(req.code, stdin_data=req.stdin, cli_args=req.cli_args)
    return JavaRunResponse(**result)


@app.post("/api/diagnose", response_model=DiagnoseResponse)
def api_diagnose(req: DiagnoseRequest) -> DiagnoseResponse:
    if not req.code.strip():
        raise HTTPException(status_code=400, detail="Please paste your Java code first.")

    try:
        diagnosis: DiagnosisOutput = diagnose_bug(req.code, req.error_message)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Gemini diagnosis failed: {exc}"
        ) from exc

    session_id = uuid.uuid4().hex
    _store_session(
        session_id,
        {
            "original_code": req.code,
            "error_message": req.error_message,
            "stdin": req.stdin,
            "cli_args": req.cli_args,
            "attempts": 0,
            "diagnosis": diagnosis.model_dump(),
        },
    )

    # Strictly omit level2_nudge, official_fix_*, and practice_problem_* until Step 3 attempt.
    return DiagnoseResponse(
        session_id=session_id,
        concept_tag=diagnosis.concept_tag,
        concept_summary=diagnosis.concept_summary,
        visual_diagram=diagnosis.visual_diagram,
        guiding_question=diagnosis.guiding_question,
    )


@app.post("/api/attempt", response_model=AttemptResponse)
def api_attempt(req: AttemptRequest) -> AttemptResponse:
    session = SESSIONS.get(req.session_id)
    if not session:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired. Please diagnose your bug again.",
        )

    if not req.student_attempt.strip():
        raise HTTPException(
            status_code=400, detail="Please submit your attempted Java fix first."
        )

    diagnosis = session["diagnosis"]
    stdin_data = req.stdin if req.stdin != "" else session.get("stdin", "")
    cli_args = req.cli_args if req.cli_args != "" else session.get("cli_args", "")
    execution = run_java_code(req.student_attempt, stdin_data=stdin_data, cli_args=cli_args)

    try:
        evaluation = evaluate_attempt(
            original_code=session["original_code"],
            error_message=session["error_message"],
            concept_tag=diagnosis["concept_tag"],
            official_fix_code=diagnosis["official_fix_code"],
            student_attempt=req.student_attempt,
            execution=execution,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Gemini evaluation failed: {exc}"
        ) from exc

    session["attempts"] = session.get("attempts", 0) + 1
    resolved = bool(evaluation["resolved"])

    # When resolved, immediately unlock Step 4 (official fix + practice problem).
    # When not yet resolved, return the Level 2 Deeper Nudge so the student can retry
    # (or explicitly click "Reveal Official Fix Anyway" via /api/reveal).
    if resolved:
        return AttemptResponse(
            resolved=True,
            attempts=session["attempts"],
            score=evaluation["score"],
            confidence=evaluation["confidence"],
            feedback=evaluation["feedback"],
            what_worked=evaluation["what_worked"],
            execution=JavaRunResponse(**execution),
            level2_nudge=None,
            original_code=session["original_code"],
            official_fix_code=diagnosis["official_fix_code"],
            official_fix_explanation=diagnosis["official_fix_explanation"],
            practice_problem_title=diagnosis["practice_problem_title"],
            practice_problem_prompt=diagnosis["practice_problem_prompt"],
            practice_problem_starter_code=diagnosis["practice_problem_starter_code"],
        )

    return AttemptResponse(
        resolved=False,
        attempts=session["attempts"],
        score=evaluation["score"],
        confidence=evaluation["confidence"],
        feedback=evaluation["feedback"],
        what_worked=evaluation["what_worked"],
        execution=JavaRunResponse(**execution),
        level2_nudge=diagnosis["level2_nudge"],
    )


@app.post("/api/reveal", response_model=RevealResponse)
def api_reveal(req: RevealRequest) -> RevealResponse:
    """Allow students who already submitted at least one attempt in Step 3 to unlock Step 4."""
    session = SESSIONS.get(req.session_id)
    if not session:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired. Please diagnose your bug again.",
        )

    if session.get("attempts", 0) < 1:
        raise HTTPException(
            status_code=403,
            detail="Submit at least one fix attempt in Step 3 before revealing the official fix.",
        )

    diagnosis = session["diagnosis"]
    return RevealResponse(
        original_code=session["original_code"],
        official_fix_code=diagnosis["official_fix_code"],
        official_fix_explanation=diagnosis["official_fix_explanation"],
        practice_problem_title=diagnosis["practice_problem_title"],
        practice_problem_prompt=diagnosis["practice_problem_prompt"],
        practice_problem_starter_code=diagnosis["practice_problem_starter_code"],
    )


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
