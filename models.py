import os
import re
from typing import List, Optional

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

load_dotenv()

MODEL_DIAGNOSE = "gemini-4-hydrogen"
MODEL_DECISION = "gemini-decision-1"

client = genai.Client()
beta_client = genai.Client(http_options={"api_version": "v1beta"})


class DiagramBox(BaseModel):
    id: str = Field(description="Short unique ID such as 'l1', 'l2', 'r1', 'r2'.")
    label: str = Field(
        description="Short variable name, array index, stack pointer, or buffer slot label (under 24 chars)."
    )
    value: str = Field(
        description="Concise value or reference shown inside the box (under 22 chars)."
    )
    highlight: bool = Field(
        default=False,
        description="True to highlight the box involved in the bug.",
    )


class DiagramLink(BaseModel):
    from_id: str = Field(description="Box id from left_boxes.")
    to_id: str = Field(description="Box id from right_boxes.")
    label: str = Field(
        default="",
        description="Very short arrow label (e.g. 'ref', '!=', 'throws NPE', 'out of bounds').",
    )
    is_bug: bool = Field(
        default=False,
        description="True if this arrow illustrates the bug.",
    )


class VisualDiagram(BaseModel):
    title: str = Field(
        description="Short diagram title (e.g. 'Stack vs. Heap References', 'Array Bounds & Loop Index', 'Stack Top Pointer')."
    )
    left_heading: str = Field(
        description="Heading for the left column (e.g. 'Stack (Variables)', 'Loop Index', 'Program Calls')."
    )
    right_heading: str = Field(
        description="Heading for the right column (e.g. 'Heap (Objects)', 'Array Memory', 'Input Buffer')."
    )
    left_boxes: List[DiagramBox] = Field(
        description="2 to 4 boxes on the left side illustrating variables, indices, or calls."
    )
    right_boxes: List[DiagramBox] = Field(
        description="1 to 4 boxes on the right side illustrating heap objects, array slots, null, or buffer tokens."
    )
    links: List[DiagramLink] = Field(
        description="1 to 4 connections between left_boxes and right_boxes showing references or accesses."
    )
    caption: str = Field(
        description="One concise sentence explaining what the diagram shows WITHOUT leaking the code fix."
    )


class DiagnosisOutput(BaseModel):
    concept_tag: str = Field(
        description="Short, clear name of the underlying Java concept behind the bug (e.g., 'Reference vs. Value Equality')."
    )
    concept_summary: str = Field(
        description="1 to 2 plain-English sentences explaining the Java concept itself without revealing the fix or corrected code."
    )
    visual_diagram: VisualDiagram = Field(
        description="Structured Stack/Heap, array-pointer, null-reference, or control-flow diagram illustrating the root concept WITHOUT leaking the fix."
    )
    guiding_question: str = Field(
        description="Exactly ONE plain-English guiding question that helps the student reason about why the bug happens, without leaking the fix or naming the replacement operator/method."
    )
    level2_nudge: str = Field(
        description="A slightly more specific Level 2 conceptual nudge (1 to 2 sentences) shown ONLY if the student's first fix attempt is still incorrect. Point toward the exact mechanism to inspect without pasting the full fixed code."
    )
    official_fix_code: str = Field(
        description="The corrected Java code snippet that fixes the bug cleanly."
    )
    official_fix_explanation: str = Field(
        description="Clear 2 to 3 sentence explanation of why the fix works, tied back to the underlying Java concept."
    )
    practice_problem_title: str = Field(
        description="Short title for a fresh beginner Java practice problem testing the same concept."
    )
    practice_problem_prompt: str = Field(
        description="A fresh, self-contained beginner Java lab practice problem on the exact same concept (different scenario from the student's original code)."
    )
    practice_problem_starter_code: str = Field(
        description="Short beginner Java starter code snippet containing a fresh bug on the same concept, runnable directly in BugBack's Java sandbox."
    )


class FeedbackOutput(BaseModel):
    feedback: str = Field(
        description="Brief 2 to 3 sentence encouraging, specific feedback on the student's attempted fix, referencing both the concept and the compiler/runtime result."
    )
    what_worked: str = Field(
        description="One concise sentence highlighting what the student understood or what to check next."
    )


DIAGNOSE_SYSTEM_INSTRUCTION = """You are BugBack, a concept-first Java lab mentor for engineering students.
A student has pasted a Java program or snippet and its error message or unexpected behavior.
Your job is to:
1. Identify the underlying Java concept behind the bug (not just the broken line).
2. Explain the concept briefly in plain words WITHOUT leaking the fix.
3. Build a crisp `visual_diagram` (Stack vs. Heap, Array Bounds/Pointer, Stack Top Pointer, Null Reference, or Input Buffer) that visually illustrates why the bug happens WITHOUT revealing the fixed code or replacement method name.
4. Ask exactly ONE plain-English guiding question that makes the student reason about the bug WITHOUT giving away the answer, replacement method, or fixed code.
5. Write a `level2_nudge` (shown only if their first fix attempt fails) that narrows their focus to the exact line or mechanism without pasting the full fixed code.
6. Produce the official corrected Java code, a clear explanation of the fix, and a fresh practice problem with runnable buggy starter code on the exact same concept (all kept strictly hidden on the server until Step 3/4).

Style rules:
- Write clean, natural sentences using commas, colons, or parentheses.
- Write out the word "and" instead of "&" in all prose fields.
- NEVER use "&", double hyphens (--), em-dashes (—), or en-dashes (–) in any prose field (concept tag, concept summary, guiding question, Level 2 nudge, diagram title, caption, explanation, or practice prompt).
- Keep diagram labels short (under 22 characters) so they render cleanly in an inline SVG diagram."""


FEEDBACK_SYSTEM_INSTRUCTION = """You are BugBack, a concept-first Java lab mentor.
Review the student's attempted fix for their Java bug along with the real javac/java execution output.
Give brief, honest, encouraging feedback (2 to 3 sentences) explaining whether their attempt resolves the underlying Java concept and why.
If their attempt is not yet resolved, do NOT paste the full solution; explain what still went wrong so they can try again with the Level 2 nudge.
Style rule: Write clean, natural sentences using commas, colons, or parentheses. Always write out "and" instead of "&", and NEVER use double hyphens (--), em-dashes (—), or en-dashes (–) in your text."""


def clean_prose(text: str) -> str:
    """Replace standalone '&' with 'and', and em-dashes/prose '--' with commas, while preserving Java operators."""
    if not text:
        return text
    cleaned = re.sub(r"\s+&\s+", " and ", text)
    cleaned = re.sub(r"\s*[—–]\s*", ", ", cleaned)
    cleaned = re.sub(r"\s+--\s+", ", ", cleaned)
    # Replace standalone prose `--` not attached to an identifier or backticked code token (e.g., preserves `i--`, `top--`, `--count`)
    cleaned = re.sub(r"(?<![A-Za-z0-9_`])--(?![A-Za-z0-9_`])", ", ", cleaned)
    cleaned = re.sub(r",\s*,+", ", ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _sanitize_diagnosis(diag: DiagnosisOutput) -> DiagnosisOutput:
    diag.concept_tag = clean_prose(diag.concept_tag)
    diag.concept_summary = clean_prose(diag.concept_summary)
    diag.guiding_question = clean_prose(diag.guiding_question)
    diag.level2_nudge = clean_prose(diag.level2_nudge)
    diag.official_fix_explanation = clean_prose(diag.official_fix_explanation)
    diag.practice_problem_title = clean_prose(diag.practice_problem_title)
    diag.practice_problem_prompt = clean_prose(diag.practice_problem_prompt)
    diag.visual_diagram.title = clean_prose(diag.visual_diagram.title)
    diag.visual_diagram.caption = clean_prose(diag.visual_diagram.caption)
    return diag


def _ensure_api_key() -> None:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key or key == "YOUR_ACTUAL_API_KEY":
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. Set a valid Gemini API key in .env or environment variables."
        )


def _format_execution_summary(execution: Optional[dict]) -> str:
    if not execution:
        return "Execution not run."
    if not execution.get("available"):
        return "Local JDK unavailable (evaluate from source code)."
    status = (
        "Compiled and ran cleanly (exit 0)"
        if execution.get("succeeded")
        else f"Failed during {execution.get('stage')} (exit {execution.get('exit_code')})"
    )
    stdout = (execution.get("stdout") or "").strip() or "(empty)"
    stderr = (execution.get("stderr") or "").strip() or "(empty)"
    return f"Status: {status}\nstdout:\n{stdout}\nstderr:\n{stderr}"


def diagnose_bug(code: str, error_message: str) -> DiagnosisOutput:
    """Live Gemini 4 Hydrogen call with Structured Outputs."""
    _ensure_api_key()

    prompt = (
        f"Student's Java code:\n```java\n{code.strip()}\n```\n\n"
        f"Error message or unexpected behavior:\n"
        f"{error_message.strip() or '(No error message provided; analyze the bug directly)'}"
    )

    interaction = client.interactions.create(
        model=MODEL_DIAGNOSE,
        system_instruction=DIAGNOSE_SYSTEM_INSTRUCTION,
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": DiagnosisOutput.model_json_schema(),
        },
    )

    if not interaction.output_text:
        raise RuntimeError("Gemini returned an empty diagnosis response.")

    diag = DiagnosisOutput.model_validate_json(interaction.output_text)
    return _sanitize_diagnosis(diag)


def evaluate_attempt(
    original_code: str,
    error_message: str,
    concept_tag: str,
    official_fix_code: str,
    student_attempt: str,
    execution: Optional[dict] = None,
) -> dict:
    """Combine real javac/java status with live gemini-decision-1 (v1beta) + gemini-4-hydrogen feedback."""
    _ensure_api_key()

    exec_summary = _format_execution_summary(execution)

    decision_input = (
        f"Java Concept: {concept_tag}\n\n"
        f"Original Buggy Code:\n```java\n{original_code.strip()}\n```\n\n"
        f"Error / Unexpected Behavior:\n{error_message.strip() or 'None provided'}\n\n"
        f"Reference Fix:\n```java\n{official_fix_code.strip()}\n```\n\n"
        f"Student's Attempted Fix:\n```java\n{student_attempt.strip()}\n```\n\n"
        f"Real javac/java Execution Result:\n{exec_summary}"
    )

    decision_result = beta_client.decisions.create(
        model=MODEL_DECISION,
        input=decision_input,
        questions={
            "fixes_root_concept": {
                "type": "noul",
                "instructions": (
                    "Based on the student's attempted Java fix and its real compiler/runtime result, "
                    "does the attempt correctly resolve the root Java concept behind the original bug?"
                ),
                "criteria": {
                    "true_description": (
                        "The student's code compiles and runs without the original bug, "
                        "and properly fixes the underlying Java concept."
                    ),
                    "false_description": (
                        "The code fails to compile, still throws the bug/exception, leaves the underlying "
                        "Java concept misused, or only bypasses the issue without fixing the concept."
                    ),
                },
            }
        },
    )

    answer = decision_result.answers["fixes_root_concept"]
    score = float(answer.noul)
    confidence = float(answer.confidence)

    exec_ok = True
    if execution and execution.get("available"):
        exec_ok = bool(execution.get("succeeded"))

    resolved = (score >= 0.65) and exec_ok

    feedback_prompt = (
        f"Java Concept: {concept_tag}\n"
        f"Decision model evaluation: {'Resolved' if resolved else 'Not yet resolved'} "
        f"(probability={score:.2f}, confidence={confidence:.2f})\n"
        f"Real javac/java Execution:\n{exec_summary}\n\n"
        f"Original Buggy Code:\n```java\n{original_code.strip()}\n```\n\n"
        f"Student's Attempted Fix:\n```java\n{student_attempt.strip()}\n```\n\n"
        f"Reference Fix (for your grading reference only; do not paste if unresolved):\n```java\n{official_fix_code.strip()}\n```"
    )

    feedback_interaction = client.interactions.create(
        model=MODEL_DIAGNOSE,
        system_instruction=FEEDBACK_SYSTEM_INSTRUCTION,
        input=feedback_prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": FeedbackOutput.model_json_schema(),
        },
    )

    if not feedback_interaction.output_text:
        raise RuntimeError("Gemini returned an empty feedback response.")

    feedback_data = FeedbackOutput.model_validate_json(feedback_interaction.output_text)

    return {
        "resolved": resolved,
        "score": round(score, 4),
        "confidence": round(confidence, 4),
        "feedback": clean_prose(feedback_data.feedback),
        "what_worked": clean_prose(feedback_data.what_worked),
    }
