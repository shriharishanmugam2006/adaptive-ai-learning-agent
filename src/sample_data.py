"""Curated sample preview questions used ONLY when Sample Preview Mode is chosen.

These are explicitly labeled in the UI and database as `sample_preview` and are
never presented as real AI-generated questions.
"""

from __future__ import annotations

import random
from typing import Dict, List

SAMPLE_QUESTION_BANK: Dict[str, List[Dict]] = {
    "easy": [
        {
            "question": "In machine learning, which learning paradigm trains a model using labeled input-output pairs?",
            "options": [
                "Supervised learning",
                "Unsupervised learning",
                "Reinforcement learning",
                "Self-organizing clustering",
            ],
            "correct_index": 0,
            "explanation": "Supervised learning maps labeled inputs to known target outputs during training.",
            "topic": "ML Fundamentals",
            "difficulty": "easy",
        },
        {
            "question": "What does the acronym PDF stand for in document processing?",
            "options": [
                "Portable Document Format",
                "Printed Data File",
                "Personal Display Form",
                "Public Document Framework",
            ],
            "correct_index": 0,
            "explanation": "PDF stands for Portable Document Format, developed to present documents consistently across platforms.",
            "topic": "Document Formats",
            "difficulty": "easy",
        },
        {
            "question": "Which data structure in Python stores items as key-value pairs?",
            "options": ["Dictionary", "List", "Tuple", "Set"],
            "correct_index": 0,
            "explanation": "A Python dictionary (dict) maps unique keys to associated values with average O(1) lookup.",
            "topic": "Python Basics",
            "difficulty": "easy",
        },
        {
            "question": "Which SQL command is used to retrieve records from a database table?",
            "options": ["SELECT", "INSERT", "DELETE", "UPDATE"],
            "correct_index": 0,
            "explanation": "SELECT queries and returns rows from one or more tables in SQL.",
            "topic": "Databases",
            "difficulty": "easy",
        },
        {
            "question": "In classification tasks, what is the purpose of a test set?",
            "options": [
                "To evaluate how well a trained model generalizes to unseen data",
                "To increase the size of the training dataset",
                "To manually rewrite input labels",
                "To replace all model hyperparameters",
            ],
            "correct_index": 0,
            "explanation": "A held-out test set provides an unbiased estimate of model performance on new data.",
            "topic": "Model Evaluation",
            "difficulty": "easy",
        },
        {
            "question": "Which HTTP status code indicates a successful request?",
            "options": ["200 OK", "404 Not Found", "500 Internal Server Error", "401 Unauthorized"],
            "correct_index": 0,
            "explanation": "Status code 200 signals that the HTTP request succeeded.",
            "topic": "Web Fundamentals",
            "difficulty": "easy",
        },
        {
            "question": "Which technique divides data into k subsets so each subset serves as validation once?",
            "options": ["k-fold cross-validation", "Feature scaling", "One-hot encoding", "Gradient clipping"],
            "correct_index": 0,
            "explanation": "k-fold cross-validation rotates the validation fold across all k partitions for more reliable evaluation.",
            "topic": "Model Evaluation",
            "difficulty": "easy",
        },
        {
            "question": "In SQLite, which clause ensures a column cannot contain duplicate values?",
            "options": ["UNIQUE", "ORDER BY", "GROUP BY", "LIMIT"],
            "correct_index": 0,
            "explanation": "The UNIQUE constraint enforces distinct values across rows for the specified column(s).",
            "topic": "Databases",
            "difficulty": "easy",
        },
    ],
    "medium": [
        {
            "question": "What is the main risk when a machine learning model achieves 99% training accuracy but only 68% validation accuracy?",
            "options": [
                "Overfitting",
                "Underfitting",
                "Data normalization",
                "Batch size saturation",
            ],
            "correct_index": 0,
            "explanation": "A large gap between high training accuracy and lower validation accuracy indicates overfitting to noise in the training data.",
            "topic": "Generalization",
            "difficulty": "medium",
        },
        {
            "question": "Why should passwords be hashed with a unique random salt before storage?",
            "options": [
                "To prevent rainbow-table lookups and hide identical passwords across users",
                "To allow administrators to decrypt passwords later",
                "To compress passwords into fewer bytes for indexing",
                "To speed up brute-force verification checks",
            ],
            "correct_index": 0,
            "explanation": "Per-user salts ensure identical passwords produce completely different hashes, thwarting precomputed rainbow tables.",
            "topic": "Security",
            "difficulty": "medium",
        },
        {
            "question": "Which metric balances precision and recall using their harmonic mean?",
            "options": ["F1-score", "Mean Squared Error", "R-squared", "Silhouette score"],
            "correct_index": 0,
            "explanation": "The F1-score is 2 * (precision * recall) / (precision + recall), ideal for imbalanced classification.",
            "topic": "Model Evaluation",
            "difficulty": "medium",
        },
        {
            "question": "In LangGraph, what connects nodes conditionally based on the current workflow state?",
            "options": [
                "Conditional edges",
                "Static schema tables",
                "Environment variables",
                "Tokenizer vocabularies",
            ],
            "correct_index": 0,
            "explanation": "Conditional edges inspect state output and route execution dynamically (for example, retrying validation failures).",
            "topic": "Agent Workflows",
            "difficulty": "medium",
        },
        {
            "question": "What does L2 (Ridge) regularization add to the loss function?",
            "options": [
                "A penalty proportional to the sum of squared weights",
                "A penalty proportional to the number of training rows",
                "A constant offset equal to the learning rate",
                "A penalty based only on the output bias term",
            ],
            "correct_index": 0,
            "explanation": "Ridge regularization discourages excessively large weights by adding λ∑w² to the objective.",
            "topic": "Regularization",
            "difficulty": "medium",
        },
        {
            "question": "Why is constant-time comparison (such as `hmac.compare_digest`) recommended when verifying password digests?",
            "options": [
                "To defend against timing side-channel attacks",
                "To automatically re-hash weak passwords",
                "To lower CPU memory usage during login",
                "To convert hex digests back into UTF-8 text",
            ],
            "correct_index": 0,
            "explanation": "Standard string equality may exit early on the first mismatch; constant-time comparison prevents leaking match length via response timing.",
            "topic": "Security",
            "difficulty": "medium",
        },
        {
            "question": "Which problem is addressed by Principal Component Analysis (PCA)?",
            "options": [
                "Dimensionality reduction while preserving maximum variance",
                "Predicting discrete class probabilities using softmax",
                "Balancing minority classes via synthetic oversampling",
                "Parsing scanned PDF documents with OCR",
            ],
            "correct_index": 0,
            "explanation": "PCA projects correlated features onto orthogonal principal components ordered by explained variance.",
            "topic": "Unsupervised Learning",
            "difficulty": "medium",
        },
        {
            "question": "Which practice prevents leaking sensitive API keys into version control?",
            "options": [
                "Storing keys in a git-ignored `.env` file and sharing only `.env.example`",
                "Hardcoding keys inside Python docstrings",
                "Embedding keys inside Streamlit sidebar markdown",
                "Saving keys inside public README setup instructions",
            ],
            "correct_index": 0,
            "explanation": "Keeping real credentials in `.env` (listed in `.gitignore`) ensures secrets never enter git history.",
            "topic": "Best Practices",
            "difficulty": "medium",
        },
    ],
    "hard": [
        {
            "question": "According to the bias-variance decomposition for squared error loss, increasing model complexity typically has what effect?",
            "options": [
                "Decreases bias while increasing variance",
                "Increases bias while decreasing variance",
                "Eliminates irreducible error completely",
                "Decreases both bias and variance indefinitely",
            ],
            "correct_index": 0,
            "explanation": "More flexible models fit training data more closely (lower bias) but fluctuate more across different training samples (higher variance).",
            "topic": "Statistical Learning Theory",
            "difficulty": "hard",
        },
        {
            "question": "Why does PBKDF2 apply hundreds of thousands of hashing iterations during key derivation?",
            "options": [
                "To significantly increase the computational cost of offline brute-force attacks",
                "To eliminate the need for per-user random salts",
                "To shorten the resulting hash digest for faster network transmission",
                "To guarantee collision freedom in a 32-bit digest",
            ],
            "correct_index": 0,
            "explanation": "Key stretching slows down every password guess, making large-scale offline cracking far more expensive.",
            "topic": "Cryptography & Auth",
            "difficulty": "hard",
        },
        {
            "question": "In transformer self-attention, why is the dot product QKᵀ divided by √d_k before applying softmax?",
            "options": [
                "To prevent large dot products from pushing softmax into regions with vanishingly small gradients",
                "To guarantee that attention weights sum to zero across each row",
                "To convert continuous embeddings into binary token masks",
                "To reduce the asymptotic complexity from O(n²) to O(n)",
            ],
            "correct_index": 0,
            "explanation": "Scaling by √d_k stabilizes the variance of dot products so softmax remains well-conditioned during backpropagation.",
            "topic": "Deep Learning",
            "difficulty": "hard",
        },
        {
            "question": "Which constraint in SQLite requires explicitly running `PRAGMA foreign_keys = ON;` on each connection for enforcement?",
            "options": [
                "Foreign key referential integrity constraints",
                "Primary key uniqueness constraints",
                "NOT NULL column constraints",
                "CHECK expression constraints",
            ],
            "correct_index": 0,
            "explanation": "SQLite disables foreign key enforcement by default per connection for legacy compatibility, so enabling the pragma is essential.",
            "topic": "Database Internals",
            "difficulty": "hard",
        },
        {
            "question": "In structured LLM output pipelines, what is the primary advantage of a retry loop controlled by a validator node in LangGraph?",
            "options": [
                "It feeds specific validation errors back into generation to guarantee schema and quality invariants",
                "It bypasses the need for defining Pydantic schemas",
                "It removes all latency from external API calls",
                "It eliminates the need for exception handling on network failures",
            ],
            "correct_index": 0,
            "explanation": "Targeted validation feedback allows self-correction on malformed options, duplicates, or missing counts before storing results.",
            "topic": "LangGraph Architecture",
            "difficulty": "hard",
        },
        {
            "question": "In binary classification with heavily skewed classes (1% positive), why can ROC-AUC appear overly optimistic compared to PR-AUC?",
            "options": [
                "Because the large number of true negatives keeps the false positive rate low despite many false alarms",
                "Because ROC-AUC ignores true positives completely",
                "Because PR-AUC always equals 1.0 when classes are imbalanced",
                "Because ROC-AUC can only be computed for balanced datasets",
            ],
            "correct_index": 0,
            "explanation": "PR-AUC focuses on precision and recall for the positive class, exposing false positives that large TN counts dilute in FPR.",
            "topic": "Model Evaluation",
            "difficulty": "hard",
        },
        {
            "question": "Which optimization occurs when parameterized SQL queries (`?` placeholders) are used instead of f-string interpolation?",
            "options": [
                "SQL injection vulnerabilities are eliminated because inputs are bound as data rather than executable SQL",
                "All tables automatically gain full-text search indexes",
                "Database file size shrinks by half",
                "Transactions become non-atomic across concurrent reads",
            ],
            "correct_index": 0,
            "explanation": "Parameter binding separates SQL syntax from user-supplied data so malicious input cannot alter the query structure.",
            "topic": "Application Security",
            "difficulty": "hard",
        },
    ],
}


def get_sample_preview_questions(difficulty: str, count: int) -> List[Dict]:
    """Return clearly-marked built-in sample preview questions for demo purposes."""
    diff = difficulty.lower() if difficulty.lower() in SAMPLE_QUESTION_BANK else "medium"
    primary = list(SAMPLE_QUESTION_BANK[diff])
    fallback = [
        q
        for level in ("medium", "easy", "hard")
        if level != diff
        for q in SAMPLE_QUESTION_BANK[level]
    ]
    pool = primary + fallback
    selected = pool[: max(1, min(count, len(pool)))]

    rng = random.Random(42 + len(selected) + hash(diff) % 100)
    results: List[Dict] = []
    for item in selected:
        options = list(item["options"])
        correct_text = options[item["correct_index"]]
        rng.shuffle(options)
        results.append(
            {
                "question": item["question"],
                "options": options,
                "correct_index": options.index(correct_text),
                "explanation": item["explanation"],
                "topic": item["topic"],
                "difficulty": item["difficulty"],
            }
        )
    return results
