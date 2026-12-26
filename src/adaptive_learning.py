"""Adaptive learning and lightweight spaced-repetition recommendations from quiz performance."""

from __future__ import annotations

from typing import Any, Dict, List


def build_adaptive_recommendations(
    topic_stats: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Transform per-topic accuracy records into mastery tiers, difficulty & review intervals."""
    recommendations: List[Dict[str, Any]] = []
    for row in topic_stats or []:
        topic = str(row.get("topic") or "General").strip()
        total = int(row.get("total") or row.get("total_questions") or 0)
        correct = int(row.get("correct") or row.get("correct_answers") or 0)
        acc = float(row.get("accuracy") if row.get("accuracy") is not None else ((correct / total * 100.0) if total else 0.0))

        if acc < 60.0:
            mastery = "Needs Review"
            recommended_difficulty = "easy"
            next_review = "Today"
            tip = "Focus on core definitions and simple examples before retrying harder questions."
        elif acc < 80.0:
            mastery = "Developing"
            recommended_difficulty = "medium"
            next_review = "In 2 days"
            tip = "Review missed questions and try medium-difficulty practice to solidify recall."
        elif total >= 5 and acc >= 90.0:
            mastery = "Mastered"
            recommended_difficulty = "hard"
            next_review = "In 14 days"
            tip = "Strong retention! Check back in two weeks or challenge yourself with hard questions."
        else:
            mastery = "Proficient"
            recommended_difficulty = "hard"
            next_review = "In 5 days"
            tip = "Great progress. A short spaced review in 5 days will lock this in."

        recommendations.append(
            {
                "topic": topic,
                "total": total,
                "correct": correct,
                "accuracy": round(acc, 1),
                "mastery": mastery,
                "recommended_difficulty": recommended_difficulty,
                "next_review": next_review,
                "tip": tip,
            }
        )

    # Sort weakest topics first so students see highest-value revisions immediately
    recommendations.sort(key=lambda r: (r["accuracy"], -r["total"]))
    return recommendations
