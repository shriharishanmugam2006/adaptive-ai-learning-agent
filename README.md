# LUMINA AI — Learn Smarter. Test Better.

An AI-powered learning and quiz generation platform that converts student study materials into interactive quizzes, trivia, flashcards, study guides, mind maps, infographics, and presentations. It includes a React + TypeScript frontend, FastAPI + Supabase backend, and the preserved Streamlit application.

## 1. Project Overview

LUMINA AI helps students practise and evaluate their knowledge by automatically generating quizzes and interactive study materials from uploaded PDF, TXT, DOCX, and PPTX study documents.

Students can upload notes, generate questions, attend quizzes, view scores, and review previous attempts.

## 2. Key Features

### 1. Login and Registration
- User registration and login.
- Username or email authentication.
- Secure password hashing using PBKDF2-SHA256.
- Separate user data storage.

### 2. Dashboard
- Total quizzes completed.
- Average score and best score.
- Quiz activity overview.
- Score tracking.

### 3. Document Upload
- Supports PDF and TXT files.
- Extracts text from uploaded documents.
- Validates file format and size.
- Displays extracted study content.
- Includes sample study notes.

### 4. AI Quiz Generation
- Generates MCQs using Google Gemini AI.
- Uses LangChain for AI integration.
- Uses LangGraph to manage the generation workflow.
- Supports Easy, Medium, and Hard difficulty levels.
- Generates four options, correct answers, topics, and explanations.
- Provides Sample Preview Mode without an API key.

### 5. Quiz Assessment
- Interactive multiple-choice questions.
- Answer selection.
- Automatic answer evaluation.
- Score calculation.
- Correct and incorrect answer identification.

### 6. Results and Reports
- Displays final score and percentage.
- Shows correct and incorrect answers.
- Provides explanations.
- Supports CSV and JSON downloads.

### 7. Quiz History
- Stores completed quiz attempts.
- Displays previous scores.
- Allows users to review and delete previous attempts.

## 3. Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend development |
| Streamlit | Frontend development |
| HTML and CSS | Interface styling |
| Google Gemini AI | AI question generation |
| LangChain | Connects Python with Gemini |
| LangGraph | Manages AI workflow |
| SQLite | Database management |
| PyPDF | PDF text extraction |
| Pandas | Result processing and reports |

## 4. System Architecture

The application follows this workflow:

1. Student registers or logs in.
2. Student uploads a PDF or TXT document.
3. Python extracts the document text.
4. LangGraph manages the AI generation workflow.
5. LangChain connects the application to Gemini AI.
6. Gemini generates multiple-choice questions.
7. The student attends the quiz.
8. Python evaluates the answers.
9. SQLite stores quiz results and history.
10. The student views scores and feedback.

## 5. Project Structure

```text
QUIZ AI/
│
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
│
├── .streamlit/
│   └── config.toml
│
├── sample_docs/
│   └── machine_learning_notes.txt
│
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── security.py
│   ├── database.py
│   ├── document_processor.py
│   ├── ai_generator.py
│   ├── sample_data.py
│   ├── styles.py
│   │
│   └── views/
│       ├── __init__.py
│       ├── auth_page.py
│       ├── dashboard_page.py
│       ├── upload_page.py
│       ├── generate_page.py
│       ├── quiz_page.py
│       ├── results_page.py
│       └── history_page.py
│
└── tests/
    └── test_workflow.py
```

## 6. Database

SQLite is used to store:

- User registration details.
- Quiz information.
- Generated questions.
- Student answers.
- Quiz scores.
- Previous quiz attempts.

## 7. Installation and Execution

### Step 1: Open CMD

```cmd
cd /d "D:\Ai quiz"
```

### Step 2: Create a virtual environment

```cmd
python -m venv .venv
```

### Step 3: Activate the environment

```cmd
.venv\Scripts\activate
```

### Step 4: Install dependencies

```cmd
pip install -r requirements.txt
```

### Step 5: Configure Gemini API

Create a `.env` file using `.env.example`.

Add your API key:

```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
```

Keep your actual API key private. Never upload `.env` to GitHub.

### Step 6: Run the application

```cmd
streamlit run app.py
```

### Step 7: Open the application

```text
http://localhost:8501
```

## 8. Sample Demonstration

1. Register a student account.
2. Log in to the application.
3. Upload a PDF or TXT study document.
4. Select the difficulty level.
5. Generate quiz questions using Gemini AI.
6. Answer the questions.
7. Submit the quiz.
8. View the final score.
9. Download the result report.
10. Review previous quiz attempts.

## 9. AI Model and Dataset

**AI Model:** Google Gemini AI.

**Dataset:** Student-uploaded PDF and TXT study materials are used as input data. The project does not require a fixed external training dataset.

Gemini is a pre-trained AI model. The application provides the uploaded study content as context for question generation; it does not train Gemini from scratch.

## 10. Expected Outcome

The system provides an interactive learning platform where students can generate quizzes from their own study materials, evaluate their knowledge, receive feedback, and track their learning progress.

## 11. Conclusion

QUIZ AI simplifies quiz preparation through artificial intelligence. It reduces manual question creation, supports self-assessment, and helps students improve their understanding through automated evaluation and feedback.