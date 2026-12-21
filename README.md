# QUIZ AI – AI-Based Automatic Quiz Generation System

A complete, functional web application built with **Python**, **Streamlit**, **Google Gemini AI**, **LangChain**, **LangGraph**, and **SQLite** that converts PDF and TXT study documents into interactive, timed multiple-choice quizzes with automatic scoring and persistent history.

---

## Key Features

1. **Login & Registration**
   - Full user registration, login (username or email), and logout.
   - Secure per-user salted **PBKDF2-SHA256** password hashing (260,000 iterations) with constant-time verification (`hmac.compare_digest`).
   - Strict input validation and per-user data isolation in SQLite.

2. **Dashboard**
   - Modern blue & teal theme with KPI cards: Total Quizzes, Completed Attempts, Average Score, and Best Score.
   - Altair area chart visualizing score trends across attempts.
   - Quick navigation buttons and recent activity feed with direct Review/Take/Delete actions.

3. **Document Upload & Text Extraction**
   - Supports `.pdf` (via `pypdf`) and `.txt` (multi-encoding UTF-8 / CP1252 / Latin-1).
   - Validates extension, size (max 15 MB), encrypted/corrupt/scanned-image PDFs, and minimum content length.
   - Displays clean extracted content with keyword filtering, document metrics, and downloadable `.txt` export.
   - Includes a bundled sample file (`sample_docs/machine_learning_notes.txt`) for quick mentor demonstrations.

4. **AI Quiz Generation (Gemini + LangChain + LangGraph)**
   - Stateful **LangGraph** workflow:
     `prepare_document` → `generate_questions` → `validate_questions` → *(conditional retry on validation issues)* → `finalize_quiz`
   - Generates MCQs with **4 distinct options**, **correct answer**, **topic tag**, **explanation**, and **easy / medium / hard** difficulty levels.
   - Uses **real Google Gemini API** via `langchain-google-genai` structured output when `GEMINI_API_KEY` is configured in `.env`.
   - **No fake AI results**: when no API key is configured, live AI generation is disabled and an explicitly labeled **Sample Preview Mode** is offered for UI/workflow demonstrations.

5. **Take Quiz**
   - One-question-at-a-time interactive layout with option cards.
   - Live countdown timer (`@st.fragment(run_every=1)`) that auto-submits at `00:00`.
   - Progress bar, answered count, Previous/Next/Clear controls, jump-to-question pills, and confirmation prompt when unanswered questions remain.

6. **Results & Export**
   - Automatic grading with final score, percentage, grade badge, correct/incorrect/unanswered counts, and elapsed time.
   - Visual answer distribution chart (Altair).
   - Filterable question-by-question review showing your selection, the correct answer, and explanation.
   - Downloadable **CSV** and **JSON** result reports.

7. **Quiz History**
   - Every completed attempt and individual answer is saved in SQLite.
   - Filter history by title search, difficulty, and source (`Gemini AI` vs `Sample Preview`).
   - Score history line chart, one-click Review, Retake, and Delete actions.

---

## Project Structure

```text
QUIZ AI/
├── app.py                        # Streamlit entry point & router
├── requirements.txt              # Python dependencies
├── .env.example                  # Environment variable template
├── .gitignore                    # Excludes .env, .venv, SQLite DBs
├── .streamlit/
│   └── config.toml               # Blue & teal theme configuration
├── sample_docs/
│   └── machine_learning_notes.txt
├── src/
│   ├── config.py                 # Env loading & app constants
│   ├── security.py               # PBKDF2 hashing & input validation
│   ├── database.py               # SQLite schema & user-scoped CRUD
│   ├── document_processor.py     # PDF/TXT validation & extraction
│   ├── ai_generator.py           # LangChain + LangGraph + Gemini pipeline
│   ├── sample_data.py            # Labeled Sample Preview question bank
│   ├── styles.py                 # Custom CSS & reusable UI components
│   └── views/
│       ├── auth_page.py
│       ├── dashboard_page.py
│       ├── upload_page.py
│       ├── generate_page.py
│       ├── quiz_page.py
│       ├── results_page.py
│       └── history_page.py
└── tests/
    └── test_workflow.py          # Automated unit, LangGraph, DB & UI tests
```

---

## Setup & Running Locally

### 1. Activate the virtual environment (or create one)
```powershell
# Using existing .venv created in this folder:
.\.venv\Scripts\activate

# Or creating a fresh environment:
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure your Gemini API key (for live AI quiz generation)
Copy `.env.example` to `.env` and insert your real Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey):
```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```
> If `.env` is absent or the key is left as the placeholder, the app automatically enters **Sample Preview Mode** and clearly labels sample quizzes so real AI generation is never faked.

### 3. Run the application
```powershell
.\.venv\Scripts\streamlit.exe run app.py
```
The app opens at `http://localhost:8501`.

### 4. Run automated tests
```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## Mentor Demo Walkthrough
1. Register a new student account on the **Login / Register** screen (and test invalid password / duplicate username validation).
2. Review the **Dashboard** KPIs.
3. Open **Upload Document** and upload any PDF/TXT (or click **Load Sample Study Notes**), inspect the extracted text, and test the keyword filter.
4. Open **AI Quiz Generator**, select difficulty (`Easy` / `Medium` / `Hard`), question count, and time limit.
   - With `GEMINI_API_KEY` set: click **Generate with Gemini AI** and inspect the **LangGraph Pipeline Execution Trace**.
   - Without an API key: click **Load Sample Preview Quiz** to demonstrate the full quiz flow honestly.
5. Take the quiz one question at a time, jump between questions, watch the live countdown timer, and submit.
6. Inspect **Results**, filter incorrect/correct answers, and download the CSV/JSON report.
7. Open **Quiz History** to view saved SQLite attempts, filter them, review past results, or retake a quiz.
