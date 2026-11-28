# BugBack

**Reason about the bug before seeing the fix.**

BugBack is a Java debugging workbench built for engineering lab courses. Instead of handing over patched code right away like a standard AI chatbot, it keeps the solution locked on the server until you diagnose the root cause and submit a working fix yourself.

* **Live App:** https://bugback-656137153592.asia-south1.run.app
* **Repository:** https://github.com/Shreyarasale/bugback-java-tutor

## Why BugBack

During college Java lab sessions, students often get stuck on subtle bugs like `Scanner.nextInt()` leaving behind an unread newline, `==` comparing string memory addresses instead of text, or loop boundary errors. Pasting that error into a regular AI chatbot immediately gives away the fixed code, helping students pass weekly checkoffs while leaving them unprepared for closed book lab exams and vivas.

BugBack enforces a server side attempt gate so the corrected code is never sent to the browser until you submit a working fix.

## How It Works

1. **Run Real Java Code:** Paste any Java program, including `package` declarations, command line `args[]`, and `Scanner` inputs, and run it inside a real `javac` and `java` sandbox to inspect actual compiler or runtime errors.
2. **Diagnose and Visualize:** **Gemini 4 Hydrogen** identifies the underlying Java concept, draws a custom inline SVG memory diagram showing Stack versus Heap pointers or buffer state, and asks one plain English guiding question without leaking the fix.
3. **Attempt and Grade:** Edit your code and submit your fix. BugBack compiles and executes your attempt while **Gemini Decision 1** grades conceptual mastery and gives targeted feedback if the fix is incomplete.
4. **Unlock and Practice:** Once your attempt passes, the server unlocks a side by side diff of the official solution alongside a fresh practice bug on the same concept.

## Tech Stack

* **Backend:** Python, FastAPI, OpenJDK (`javac` and `java` subprocess sandbox)
* **AI Models:** `gemini-4-hydrogen` (root cause diagnosis and SVG diagrams), `gemini-decision-1` (attempt grading)
* **Deployment:** Docker, Google Cloud Run (`asia-south1`)

## Run Locally

### Prerequisites
* Python 3.11 or higher
* Java JDK (`javac` and `java` available in your system PATH)
* A Gemini API key from Google AI Studio

### 1. Clone the Repository and Set Up a Virtual Environment
```bash
git clone [https://github.com/Shreyarasale/bugback-java-tutor.git](https://github.com/Shreyarasale/bugback-java-tutor.git)
cd bugback-java-tutor
python -m venv venv
