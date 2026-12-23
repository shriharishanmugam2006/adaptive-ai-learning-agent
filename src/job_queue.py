"""Fair non-blocking background quiz generation queue for multiple simultaneous students."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional

from src.api_manager import DuplicateRequestError
from src.config import get_rate_limit_config
from src.database import Database
from src.provider_manager import generate_quiz

_MAX_RETAINED_JOBS = 150


@dataclass
class GenerationJob:
    job_id: str
    user_id: int
    title: str
    provider: str
    difficulty: str
    num_questions: int
    topic_focus: str
    time_limit_minutes: int
    document_id: int
    status: str = "queued"  # queued | running | completed | failed
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    quiz_id: Optional[int] = None
    source: Optional[str] = None
    model_name: Optional[str] = None
    cached: bool = False
    partial_reused: int = 0
    fallback_used: bool = False
    trace: List[str] = field(default_factory=list)
    error_message: str = ""
    error_type: str = ""


class FairQuizJobQueue:
    """Bounded FIFO background queue allowing students to keep using the app while waiting.

    Enforces:
    - One active (queued or running) job per student so no user can flood the queue.
    - Bounded worker pool matching configured max concurrency.
    - Quiz persistence inside the worker so results are saved even if the student navigates away.
    """

    def __init__(self, max_workers: int = 3) -> None:
        self._lock = threading.Lock()
        self._max_workers = max(1, int(max_workers))
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers, thread_name_prefix="quiz-ai-worker"
        )
        self._jobs: Dict[str, GenerationJob] = {}
        self._order: Deque[str] = deque()
        self._pending_queue: List[str] = []
        self._active_by_user: Dict[int, str] = {}
        self._latest_by_user: Dict[int, str] = {}

    def _prune_locked(self) -> None:
        while len(self._order) > _MAX_RETAINED_JOBS:
            oldest_id = self._order[0]
            oldest = self._jobs.get(oldest_id)
            if oldest and oldest.status in ("queued", "running"):
                break
            self._order.popleft()
            self._jobs.pop(oldest_id, None)

    def _snapshot_locked(self, job: GenerationJob) -> Dict[str, Any]:
        position = 0
        if job.status == "queued":
            try:
                position = self._pending_queue.index(job.job_id) + 1
            except ValueError:
                position = 0
        return {
            "job_id": job.job_id,
            "user_id": job.user_id,
            "title": job.title,
            "provider": job.provider,
            "difficulty": job.difficulty,
            "num_questions": job.num_questions,
            "status": job.status,
            "queue_position": position,
            "total_queued": len(self._pending_queue),
            "quiz_id": job.quiz_id,
            "source": job.source,
            "model_name": job.model_name,
            "cached": job.cached,
            "partial_reused": job.partial_reused,
            "fallback_used": job.fallback_used,
            "trace": list(job.trace),
            "error_message": job.error_message,
            "error_type": job.error_type,
            "elapsed_seconds": round(
                (job.finished_at or time.time()) - job.created_at, 1
            ),
        }

    def enqueue(
        self,
        db: Database,
        user_id: int,
        document_id: int,
        document_text: str,
        title: str,
        difficulty: str,
        num_questions: int,
        topic_focus: str,
        time_limit_minutes: int,
        provider: str,
        local_model_name: Optional[str] = None,
        bypass_cache: bool = False,
        allow_local_fallback: bool = True,
    ) -> Dict[str, Any]:
        """Queue a quiz generation job and return its initial snapshot immediately."""
        with self._lock:
            existing_id = self._active_by_user.get(user_id)
            if existing_id:
                existing = self._jobs.get(existing_id)
                if existing and existing.status in ("queued", "running"):
                    raise DuplicateRequestError(
                        "You already have a quiz generation job in progress. "
                        "You can browse other pages while it completes."
                    )

            job_id = uuid.uuid4().hex[:12]
            job = GenerationJob(
                job_id=job_id,
                user_id=user_id,
                title=title.strip() or "AI Generated Quiz",
                provider=provider,
                difficulty=difficulty,
                num_questions=int(num_questions),
                topic_focus=topic_focus,
                time_limit_minutes=int(time_limit_minutes),
                document_id=document_id,
            )
            self._jobs[job_id] = job
            self._order.append(job_id)
            self._pending_queue.append(job_id)
            self._active_by_user[user_id] = job_id
            self._latest_by_user[user_id] = job_id
            self._prune_locked()
            initial_snap = self._snapshot_locked(job)

        self._executor.submit(
            self._run_job,
            job_id,
            db,
            document_text,
            local_model_name,
            bypass_cache,
            allow_local_fallback,
        )
        return initial_snap

    def _run_job(
        self,
        job_id: str,
        db: Database,
        document_text: str,
        local_model_name: Optional[str],
        bypass_cache: bool,
        allow_local_fallback: bool,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            if job_id in self._pending_queue:
                self._pending_queue.remove(job_id)
            job.status = "running"
            job.started_at = time.time()

        try:
            result = generate_quiz(
                document_text=document_text,
                difficulty=job.difficulty,
                num_questions=job.num_questions,
                topic_focus=job.topic_focus,
                provider=job.provider,
                local_model_name=local_model_name,
                user_id=job.user_id,
                bypass_cache=bypass_cache,
                allow_local_fallback=allow_local_fallback,
                db=db,
            )
            quiz_id = db.create_quiz(
                user_id=job.user_id,
                document_id=job.document_id,
                title=job.title,
                topic_focus=job.topic_focus,
                difficulty=job.difficulty,
                time_limit_minutes=job.time_limit_minutes,
                source=result["source"],
                questions=result["questions"],
                model_name=result["model_name"],
            )
            with self._lock:
                job.status = "completed"
                job.quiz_id = quiz_id
                job.source = result["source"]
                job.model_name = result["model_name"]
                job.cached = bool(result.get("cached"))
                job.partial_reused = int(result.get("partial_reused", 0))
                job.fallback_used = bool(result.get("fallback_used"))
                job.trace = list(result.get("trace", []))
                job.finished_at = time.time()
                self._active_by_user.pop(job.user_id, None)
        except Exception as exc:
            with self._lock:
                job.status = "failed"
                job.error_message = str(exc)
                job.error_type = type(exc).__name__
                job.finished_at = time.time()
                self._active_by_user.pop(job.user_id, None)

    def get_user_latest_job(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            jid = self._latest_by_user.get(user_id)
            if not jid:
                return None
            job = self._jobs.get(jid)
            return self._snapshot_locked(job) if job else None

    def get_job(self, job_id: str, user_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or job.user_id != user_id:
                return None
            return self._snapshot_locked(job)

    def dismiss_user_job(self, user_id: int) -> None:
        with self._lock:
            jid = self._latest_by_user.get(user_id)
            if jid and self._jobs.get(jid) and self._jobs[jid].status in ("completed", "failed"):
                self._latest_by_user.pop(user_id, None)

    def queue_stats(self) -> Dict[str, int]:
        with self._lock:
            running = sum(1 for j in self._jobs.values() if j.status == "running")
            return {
                "max_workers": self._max_workers,
                "queued": len(self._pending_queue),
                "running": running,
            }


# Process-wide shared fair queue
quiz_job_queue = FairQuizJobQueue(
    max_workers=max(2, get_rate_limit_config()["max_concurrent_requests"])
)
