from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from template.agent.plan_api import plan_api

logger = logging.getLogger(__name__)


class TodoStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"


class TodoItem(BaseModel):
    id: int = Field(..., description="Sequential identifier for the task within the plan")
    title: str = Field(..., description="Short label for the task")
    description: str = Field(..., description="Detailed instructions for the task")
    suggested_tool: Optional[str] = Field(
        default=None,
        description="Optional hint about which tool is best suited for the task",
    )
    success_criteria: Optional[str] = Field(
        default=None,
        description="Measurable criteria that define when the task is complete",
    )
    status: TodoStatus = Field(default=TodoStatus.PENDING)
    result: Optional[str] = Field(default=None, description="Latest output or notes for the task")
    started_at: Optional[str] = Field(default=None, description="ISO timestamp when execution began")
    finished_at: Optional[str] = Field(default=None, description="ISO timestamp when execution completed")
    max_retries: int = Field(default=1, description="Maximum number of retries allowed for this task")
    remote_id: Optional[str] = Field(
        default=None,
        description="Identifier of the task inside the external planner API",
    )


class TodoPlan(BaseModel):
    goal: str
    steps: List[TodoItem]
    created_at: str
    updated_at: str
    session_id: Optional[int] = Field(default=None, description="Session identifier associated with the plan")
    user_id: Optional[int] = Field(default=None, description="User identifier associated with the plan")
    remote_id: Optional[str] = Field(default=None, description="Identifier of the plan inside the external planner API")
    title: Optional[str] = Field(default=None, description="Display title for the plan")

    def summary(self) -> List[Dict[str, str]]:
        """Return a user-friendly summary of each task."""
        items: List[Dict[str, str]] = []
        for step in self.steps:
            items.append(
                {
                    "id": str(step.id),
                    "title": step.title,
                    "status": step.status.value,
                    "result": step.result or "",
                }
            )
        return items


class TodoManager:
    """Persist and manage todo plans per (session, user)."""

    def __init__(self, storage_dir: str = "memories/todos"):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)
        self._cache: Dict[str, TodoPlan] = {}

    @staticmethod
    def _make_key(session_id: int, user_id: int) -> str:
        return f"{session_id}_{user_id}"

    def _file_path(self, key: str) -> str:
        return os.path.join(self.storage_dir, f"todo_{key}.json")

    def _load_from_disk(self, key: str) -> Optional[TodoPlan]:
        path = self._file_path(key)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return TodoPlan(**data)

    def _save_to_disk(self, key: str, plan: TodoPlan) -> None:
        path = self._file_path(key)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan.model_dump(), f, ensure_ascii=False, indent=2)

    def get_plan(self, session_id: int, user_id: int) -> Optional[TodoPlan]:
        key = self._make_key(session_id, user_id)
        plan = self._cache.get(key)
        if plan is None:
            plan = self._load_from_disk(key)
            if plan:
                self._cache[key] = plan

        if plan:
            if plan.session_id is None:
                plan.session_id = session_id
            if plan.user_id is None:
                plan.user_id = user_id

        return plan

    def clear_plan(self, session_id: int, user_id: int) -> None:
        key = self._make_key(session_id, user_id)
        plan = self.get_plan(session_id, user_id)
        if plan and plan.remote_id:
            deleted = plan_api.delete_plan(plan_id=plan.remote_id)
            if not deleted:
                logger.warning(
                    "Unable to delete remote plan %s for session %s user %s",
                    plan.remote_id,
                    session_id,
                    user_id,
                )
        self._cache.pop(key, None)
        path = self._file_path(key)
        if os.path.exists(path):
            os.remove(path)

    def create_plan(
        self,
        session_id: int,
        user_id: int,
        goal: str,
        steps: List[TodoItem],
    ) -> TodoPlan:
        now = datetime.now(timezone.utc).isoformat()
        plan_title = self._build_plan_title(goal, session_id)
        normalized_steps = [
            step.model_copy(update={"id": i + 1, "status": TodoStatus.PENDING})
            for i, step in enumerate(steps)
        ]
        plan = TodoPlan(
            goal=goal,
            steps=normalized_steps,
            created_at=now,
            updated_at=now,
            session_id=session_id,
            user_id=user_id,
            title=plan_title,
        )
        key = self._make_key(session_id, user_id)
        self._cache[key] = plan
        self._save_to_disk(key, plan)
        self._sync_remote_plan(session_id, user_id, key, plan)
        return plan

    def upsert_plan(
        self,
        session_id: int,
        user_id: int,
        plan: TodoPlan,
    ) -> TodoPlan:
        key = self._make_key(session_id, user_id)
        plan.updated_at = datetime.now(timezone.utc).isoformat()
        self._cache[key] = plan
        self._save_to_disk(key, plan)
        return plan

    def _update_step(
        self,
        session_id: int,
        user_id: int,
        step_id: int,
        status: TodoStatus,
        result: Optional[str] = None,
    ) -> TodoItem:
        plan = self.get_plan(session_id, user_id)
        if not plan:
            raise ValueError("Todo plan not found for this session.")
        for step in plan.steps:
            if step.id == step_id:
                timestamp = datetime.now(timezone.utc).isoformat()
                if status == TodoStatus.IN_PROGRESS:
                    step.started_at = timestamp
                    step.finished_at = None
                if status in (TodoStatus.SUCCESS, TodoStatus.FAILED):
                    step.finished_at = timestamp
                if status == TodoStatus.PENDING:
                    step.started_at = None
                    step.finished_at = None
                step.status = status
                if result is not None:
                    step.result = result
                plan.updated_at = timestamp
                self.upsert_plan(session_id, user_id, plan)
                self._sync_remote_task(plan, step)
                return step
        raise ValueError(f"Step {step_id} not found in todo plan.")

    def _sync_remote_plan(self, session_id: int, user_id: int, key: str, plan: TodoPlan) -> None:
        if not plan_api.enabled:
            return

        steps_payload = self._prepare_steps_for_remote(plan)
        try:
            remote_result = plan_api.create_plan(
                session_id=session_id,
                goal_text=plan.goal,
                plan_title=plan.title or self._build_plan_title(plan.goal, session_id),
                steps=steps_payload,
            )
        except Exception as exc:  # pragma: no cover - defensive logging
            logger.warning(
                "Planner API create_plan raised an exception for session %s user %s: %s",
                session_id,
                user_id,
                exc,
            )
            return

        if not remote_result:
            logger.debug("Planner API did not create a remote plan for session %s.", session_id)
            return

        plan.remote_id = remote_result.id
        if remote_result.title:
            plan.title = remote_result.title

        self._apply_remote_plan_result(plan, remote_result)
        self._cache[key] = plan
        self._save_to_disk(key, plan)
        logger.info(
            "Synchronized plan %s for session %s with external planner.",
            plan.remote_id,
            session_id,
        )

    def _prepare_steps_for_remote(self, plan: TodoPlan) -> List[Dict[str, Optional[str]]]:
        payload: List[Dict[str, Optional[str]]] = []
        for step in plan.steps:
            payload.append(
                {
                    "order_no": step.id,
                    "title": step.title,
                    "description": step.description,
                    "success_criteria": step.success_criteria,
                    "suggested_tool": step.suggested_tool,
                    "max_retries": step.max_retries,
                }
            )
        return payload

    def _apply_remote_plan_result(self, plan: TodoPlan, remote_result) -> None:
        lookup = {task.order_no: task for task in remote_result.tasks}
        for step in plan.steps:
            remote_task = lookup.get(step.id)
            if not remote_task:
                continue
            step.remote_id = remote_task.id
            if remote_task.max_retries is not None:
                step.max_retries = remote_task.max_retries
            if remote_task.result:
                step.result = remote_task.result
            if remote_task.status:
                normalized = str(remote_task.status).lower()
                if normalized in TodoStatus._value2member_map_:
                    step.status = TodoStatus(normalized)
        plan.updated_at = datetime.now(timezone.utc).isoformat()

    def _sync_remote_task(self, plan: TodoPlan, step: TodoItem) -> None:
        if not (plan_api.enabled and plan.remote_id and step.remote_id):
            return
        success = plan_api.update_task_status(
            task_id=step.remote_id,
            status=step.status.value,
            result=step.result,
        )
        if not success:
            logger.warning(
                "Unable to update status %s for remote task %s in plan %s",
                step.status.value,
                step.remote_id,
                plan.remote_id,
            )

    @staticmethod
    def _build_plan_title(goal: str, session_id: int) -> str:
        base = (goal or "").strip().replace("\n", " ")
        if not base:
            base = f"Session {session_id}"
        if len(base) > 80:
            base = base[:77].rstrip() + "..."
        return f"Plan – {base}"

    def mark_in_progress(self, session_id: int, user_id: int, step_id: int) -> TodoItem:
        return self._update_step(session_id, user_id, step_id, TodoStatus.IN_PROGRESS)

    def mark_pending(
        self,
        session_id: int,
        user_id: int,
        step_id: int,
        result: Optional[str] = None,
    ) -> TodoItem:
        return self._update_step(session_id, user_id, step_id, TodoStatus.PENDING, result=result)

    def mark_success(
        self,
        session_id: int,
        user_id: int,
        step_id: int,
        result: Optional[str] = None,
    ) -> TodoItem:
        return self._update_step(session_id, user_id, step_id, TodoStatus.SUCCESS, result=result)

    def mark_failed(
        self,
        session_id: int,
        user_id: int,
        step_id: int,
        result: Optional[str] = None,
    ) -> TodoItem:
        return self._update_step(session_id, user_id, step_id, TodoStatus.FAILED, result=result)

    def export_plan(self, session_id: int, user_id: int) -> Optional[Dict[str, object]]:
        plan = self.get_plan(session_id, user_id)
        if not plan:
            return None
        return plan.model_dump()


todo_manager = TodoManager()
