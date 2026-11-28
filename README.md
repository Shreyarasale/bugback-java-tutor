
# BugBack

**Reason about the bug before seeing the fix.**

BugBack is a Java debugging workbench built for engineering lab courses. Instead of handing over patched code right away like a standard AI chatbot, it keeps the solution locked on the server until you diagnose the root cause and submit a working fix yourself.

* **Live App:** https://bugback-656137153592.asia-south1.run.app
* **Repository:** https://github.com/Shreyarasale/bugback-java-tutor

## Why BugBack

During college Java lab sessions, students often get stuck on subtle bugs like `Scanner.nextInt()` leaving behind an unread newline, `==` comparing string memory addresses instead of text, or loop boundary errors. Pasting that error into a regular AI chatbot immediately gives away the fixed code, helping students pass weekly checkoffs while leaving them unprepared for closed-book lab exams and vivas.

BugBack enforces a server-side attempt gate so the corrected code is never sent to the browser until you submit a working fix.

## How It Works

1. **Run Real Java Code:** Paste any Java program, including `package` declarations, command-line `args[]`, and `Scanner` inputs, and run it inside a real `javac` and `java` sandbox to inspect actual compiler or runtime errors.
2. **Diagnose and Visualize:** **Gemini 4 Hydrogen** identifies the underlying Java concept, draws a custom inline SVG memory diagram showing Stack versus Heap pointers or buffer state, and asks one plain-English guiding question without leaking the fix.
3. **Attempt and Grade:** Edit your code and submit your fix. BugBack compiles and executes your attempt while **Gemini Decision 1** grades conceptual mastery and gives targeted feedback if the fix is incomplete.
4. **Unlock and Practice:** Once your attempt passes, the server unlocks a side-by-side diff of the official solution alongside a fresh practice bug on the same concept.

## Tech Stack

* **Frontend:** HTML5, CSS3, Vanilla JavaScript, CodeMirror
* **Backend:** Python 3.11+, FastAPI, Uvicorn, OpenJDK (`javac` and `java` subprocess sandbox)
* **AI Models:** `gemini-4-hydrogen` (root-cause diagnosis and SVG diagrams), `gemini-decision-1` (attempt grading)
* **Deployment:** Docker, Google Cloud Run (`asia-south1`)

## Setup and Run Locally

### Prerequisites
* **Python 3.11 or higher**
* **Java JDK (OpenJDK 17+):** Make sure both `javac` and `java` are installed and available in your system `PATH` (check with `javac -version`).
* **Gemini API Key:** Get an API key from [Google AI Studio](https://aistudio.google.com/).

### 1. Clone the Repository and Set Up a Virtual Environment
bash
git clone [https://github.com/Shreyarasale/bugback-java-tutor.git](https://github.com/Shreyarasale/bugback-java-tutor.git)
cd bugback-java-tutor
python -m venv venv

Activate the virtual environment:

Windows (PowerShell):

PowerShell
.\venv\Scripts\Activate.ps1
macOS / Linux:

Bash
source venv/bin/activate

2. Install Dependencies
Bash
pip install -r requirements.txt
3. Create the .env File
In the root folder (bugback-java-tutor/), create a file named .env and add your Gemini API key (make sure .env is in .gitignore so your key is never pushed to GitHub):

Windows (PowerShell):

PowerShell
New-Item -Path .env -ItemType File -Value "GEMINI_API_KEY=your_api_key_here"
macOS / Linux:

Bash
echo "GEMINI_API_KEY=your_api_key_here" > .env
Replace your_api_key_here with your actual Gemini API key.

4. Start the Server and Run the App
Bash
uvicorn main:app --reload
Open http://127.0.0.1:8000 in your browser, paste a buggy Java program, fill in CLI Args or Program Stdin (Scanner) if your code reads input, and click Run Java.

Run with Docker
To build and run the containerized environment (including OpenJDK and Python) locally:

Bash
docker build -t bugback .
docker run -p 8080:8080 --env-file .env bugback
Open http://localhost:8080 in your browser.
