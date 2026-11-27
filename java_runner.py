import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple

MAX_OUTPUT_CHARS = 4000
COMPILE_TIMEOUT_SEC = 5
RUN_TIMEOUT_SEC = 3


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... [output truncated]"


def _extract_package(source: str) -> Optional[str]:
    match = re.search(r"^\s*package\s+([\w.]+)\s*;", source, flags=re.MULTILINE)
    return match.group(1) if match else None


def _find_main_class(source: str) -> str:
    """Detect whichever class defines public static void main(String[] args)."""
    class_matches = list(re.finditer(r"\b(?:public\s+)?class\s+([A-Za-z_]\w*)", source))
    if not class_matches:
        return "Main"

    main_match = re.search(
        r"\b(?:public\s+static|static\s+public)\s+void\s+main\s*\(", source
    )
    if main_match:
        main_pos = main_match.start()
        chosen = class_matches[0].group(1)
        for m in class_matches:
            if m.start() < main_pos:
                chosen = m.group(1)
            else:
                break
        return chosen

    pub_match = re.search(r"\bpublic\s+class\s+([A-Za-z_]\w*)", source)
    if pub_match:
        return pub_match.group(1)
    return class_matches[0].group(1)


def _prepare_java_source(code: str) -> Tuple[str, str, str]:
    """Return (filename, fully_qualified_main_class, full_java_source).

    Supports:
    1. Full pasted Java programs with `package ...;`, `public class ...`, or multiple classes.
    2. Bare beginner snippets without a class/main method (auto-wrapped in Main.main with java.util.*).
    """
    stripped = code.strip()
    has_class = bool(re.search(r"\bclass\s+[A-Za-z_]\w*", stripped))

    if has_class:
        pkg = _extract_package(stripped)
        pub_match = re.search(r"\bpublic\s+class\s+([A-Za-z_]\w*)", stripped)
        main_class = _find_main_class(stripped)
        filename = f"{pub_match.group(1)}.java" if pub_match else f"{main_class}.java"
        fqcn = f"{pkg}.{main_class}" if pkg else main_class
        return filename, fqcn, stripped

    # Wrap bare beginner snippet inside Main.main() with java.util.* (includes Scanner)
    import_lines = []
    body_lines = []
    for line in stripped.splitlines():
        if re.match(r"^\s*import\s+[\w.*]+\s*;\s*$", line):
            import_lines.append(line.strip())
        else:
            body_lines.append("        " + line)

    if not any("java.util.*" in imp for imp in import_lines):
        import_lines.insert(0, "import java.util.*;")

    imports_block = "\n".join(import_lines)
    body_block = "\n".join(body_lines)
    wrapped = (
        f"{imports_block}\n\n"
        f"public class Main {{\n"
        f"    public static void main(String[] args) throws Exception {{\n"
        f"{body_block}\n"
        f"    }}\n"
        f"}}\n"
    )
    return "Main.java", "Main", wrapped


def run_java_code(code: str, stdin_data: str = "", cli_args: str = "") -> dict:
    """Compile (`javac -d`) and run (`java -cp`) Java code in an isolated temp dir with 3s timeout & 64MB cap."""
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")

    if not javac_path or not java_path:
        return {
            "available": False,
            "compiled": False,
            "succeeded": False,
            "stage": "unavailable",
            "exit_code": None,
            "stdout": "",
            "stderr": "JDK (javac/java) is not installed in this local environment. Full sandboxed Java execution runs inside Docker / Cloud Run.",
            "timed_out": False,
            "duration_ms": 0,
        }

    if not code.strip():
        return {
            "available": True,
            "compiled": False,
            "succeeded": False,
            "stage": "validation",
            "exit_code": -1,
            "stdout": "",
            "stderr": "No Java code provided.",
            "timed_out": False,
            "duration_ms": 0,
        }

    filename, fqcn, source = _prepare_java_source(code)
    try:
        parsed_args = shlex.split(cli_args.strip()) if cli_args and cli_args.strip() else []
    except ValueError:
        parsed_args = cli_args.strip().split()

    start = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="bugback_java_") as tmpdir:
        src_path = Path(tmpdir) / filename
        src_path.write_text(source, encoding="utf-8")

        # 1. Compile with `javac -d <tmpdir>` so package directories are generated automatically
        try:
            comp = subprocess.run(
                [javac_path, "-encoding", "UTF-8", "-d", tmpdir, str(src_path)],
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=COMPILE_TIMEOUT_SEC,
            )
        except subprocess.TimeoutExpired:
            elapsed = int((time.monotonic() - start) * 1000)
            return {
                "available": True,
                "compiled": False,
                "succeeded": False,
                "stage": "compile",
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Compilation timed out after {COMPILE_TIMEOUT_SEC}s.",
                "timed_out": True,
                "duration_ms": elapsed,
            }

        if comp.returncode != 0:
            elapsed = int((time.monotonic() - start) * 1000)
            return {
                "available": True,
                "compiled": False,
                "succeeded": False,
                "stage": "compile",
                "exit_code": comp.returncode,
                "stdout": _truncate(comp.stdout),
                "stderr": _truncate(comp.stderr),
                "timed_out": False,
                "duration_ms": elapsed,
            }

        # 2. Run with `java` using fully qualified class name + CLI args + stdin
        cmd = [
            java_path,
            "-Xmx64m",
            "-XX:ActiveProcessorCount=1",
            "-Djava.awt.headless=true",
            "-cp",
            tmpdir,
            fqcn,
            *parsed_args,
        ]
        try:
            run = subprocess.run(
                cmd,
                cwd=tmpdir,
                input=stdin_data or "",
                capture_output=True,
                text=True,
                timeout=RUN_TIMEOUT_SEC,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            out_so_far = exc.stdout if isinstance(exc.stdout, str) else ""
            return {
                "available": True,
                "compiled": True,
                "succeeded": False,
                "stage": "runtime",
                "exit_code": -1,
                "stdout": _truncate(out_so_far),
                "stderr": f"Execution timed out after {RUN_TIMEOUT_SEC}s (possible infinite loop or waiting for stdin).",
                "timed_out": True,
                "duration_ms": elapsed,
            }

        elapsed = int((time.monotonic() - start) * 1000)
        return {
            "available": True,
            "compiled": True,
            "succeeded": run.returncode == 0,
            "stage": "runtime",
            "exit_code": run.returncode,
            "stdout": _truncate(run.stdout),
            "stderr": _truncate(run.stderr),
            "timed_out": False,
            "duration_ms": elapsed,
        }
