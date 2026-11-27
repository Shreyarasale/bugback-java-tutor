# BugBack: Design and Architecture

## Overview

**BugBack** is a focused, single-page Java debugging workbench built around a strict 4-step reasoning loop: **Paste → Diagnose and Hint → Attempt → Reveal**. Instead of handing out copy-paste fixes, BugBack combines live Gemini 4 concept diagnosis, visual mental-model tracing, calibrated decision scoring, and real sandboxed `javac`/`java` execution.

- **Live Deployment:** `https://bugback-915025880613.asia-south1.run.app` (Google Cloud Run, `geminisprints26blr-3892`, `asia-south1`)
- **Constraints:** No login/accounts, no database, single-page FastAPI + HTML/CSS/JS app, 100% live Gemini API calls (zero mocks, no custom `temperature`/`top_p`/`top_k`, and no `minimal` thinking level).

---

## Architecture

```
Browser (Minimal Split-Pane Workbench, static/index.html)
  ├── Minimal Top Bar: BugBack logo · 4-step progress tracker · "Load Sample Bug ▾" dropdown
  ├── Left Pane: Clean CodeMirror Java Editor + Error / CLI Args / Stdin inputs + Live javac Console
  └── Right Pane: Logic Trace (Concept Tag + Inline SVG Diagram + Guiding Question
                  + Mastery and Compiler Badge + Level 2 Deeper Nudge + Unlocked Diff and Practice)
        │
        ▼ HTTP JSON (FastAPI, main.py, bound to 0.0.0.0:$PORT)
        ├── POST /api/run-java  ──► java_runner.py (`javac -d` + `java -cp`, 3s timeout, -Xmx64m)
        ├── POST /api/diagnose  ──► models.py ──► gemini-4-hydrogen (client.interactions.create)
        │                                          Holds level2_nudge, official_fix_*, practice_* server-side
        ├── POST /api/attempt   ──► java_runner.py (compiles and runs student's fix with CLI args and stdin)
        │                       └── models.py ──► gemini-decision-1 (v1beta beta_client.decisions.create)
        │                                     ──► gemini-4-hydrogen (concise feedback)
        │                           • If resolved: unlocks Step 4 (diff and practice problem)
        │                           • If unresolved: returns Level 2 Deeper Nudge for another try
        └── POST /api/reveal    ──► Unlocks Step 4 only after >= 1 attempt has been submitted
```

---

## Gemini Model Routing (`models.py`)

| Stage | Model | SDK Surface | Purpose |
|---|---|---|---|
| **Step 2: Diagnosis** | `gemini-4-hydrogen` | `client = genai.Client()` → `client.interactions.create(...)` | Structured Output (`DiagnosisOutput`) returning `concept_tag`, `concept_summary`, `visual_diagram`, `guiding_question`, and server-held `level2_nudge`, `official_fix_*`, and `practice_problem_*`. Uses default Gemini 4 sampling and thinking, with clean prose formatting (no `&`, `--`, or em-dashes). |
| **Step 3: Mastery Evaluation** | `gemini-decision-1` | `beta_client = genai.Client(http_options={"api_version": "v1beta"})` → `beta_client.decisions.create(...)` | Calibrated `noul` (yes/no) decision combining the student's code, reference fix, and real `javac`/`java` stdout/stderr. Combined with compiler pass status (`resolved = score >= 0.65 and exec_ok`). |
| **Step 3: Targeted Feedback** | `gemini-4-hydrogen` | `client.interactions.create(...)` | Structured `FeedbackOutput` providing 2 to 3 sentences of concise, non-spoiling feedback. |

---

## Sandboxed Java Execution (`java_runner.py` and `Dockerfile`)

- Container image (`python:3.11-slim`) installs `default-jdk-headless`.
- Supports **any pasted Java program**:
  - **Packages:** Compiles with `javac -d <tmpdir>` and executes `java -cp <tmpdir> <package>.<MainClass>`.
  - **Multi-class programs:** Detects whichever class defines `public static void main(String[] args)`.
  - **Bare snippets:** Auto-wraps code without a `class` declaration inside `public class Main` with `import java.util.*;`.
  - **CLI Args and Stdin:** Passes `cli_args` to `main(String[] args)` and pipes `stdin` to `System.in` for `Scanner` programs.
- **Safety:** Isolated `tempfile.TemporaryDirectory`, 5s compile timeout, 3s runtime timeout, `-Xmx64m` heap cap, single-core limit, and 4,000-character output truncation.

---

## Anti-Spoiler and Secret Hygiene

- `POST /api/diagnose` never returns `level2_nudge`, `official_fix_code`, `official_fix_explanation`, or `practice_problem_*`.
- `POST /api/reveal` enforces `attempts >= 1` (HTTP 403 otherwise).
- `.env` is excluded in both `.gitignore` and `.dockerignore`; `GEMINI_API_KEY` is injected at runtime via Cloud Run `--set-env-vars`.
