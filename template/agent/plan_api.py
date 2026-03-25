from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence
from urllib.parse import urlparse

import requests

from template.configs.environments import get_environment_variables

logger = logging.getLogger(__name__)


@dataclass
class PlanAPITask:
    """Represents a task returned by the external planner API."""

    id: str
    order_no: int
    title: str
    description: Optional[str] = None
    status: Optional[str] = None
    result: Optional[str] = None
    max_retries: Optional[int] = None


@dataclass
class PlanAPICreateResult:
    """Represents the remote plan created via the planner API."""

    id: str
    title: Optional[str]
    goal_text: Optional[str]
    tasks: List[PlanAPITask]


class PlanAPI:
    """Thin client around the Hasura-powered planner GraphQL API."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        admin_secret: Optional[str] = None,
        trigger: Optional[str] = None,
        priority: Optional[int] = None,
        default_max_retries: Optional[int] = None,
        timeout: float = 10.0,
        session: Optional[requests.Session] = None,
    ):
        env = get_environment_variables()
        self.endpoint = endpoint or env.PLAN_API_URL
        self.admin_secret = admin_secret or env.PLAN_API_ADMIN_SECRET
        self.trigger = trigger or env.PLAN_API_TRIGGER
        self.priority = priority or env.PLAN_API_PRIORITY
        self.default_max_retries = default_max_retries or env.PLAN_API_MAX_RETRIES
        self.timeout = timeout
        self.session = session or requests.Session()
        self.enabled = bool(self.endpoint and self.admin_secret)

        parsed = urlparse(self.endpoint or "")
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else None

        # Emulate headers from the user's cURL example to avoid strict edge protections
        self._base_headers: Dict[str, str] = {
            "accept": "*/*",
            "accept-language": "en-US,en;q=0.9,vi-VN;q=0.8,vi;q=0.7",
            "content-type": "application/json",
            "priority": "u=1, i",
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "sec-ch-ua": '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "user-agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/141.0.0.0 Safari/537.36"
            ),
            "x-hasura-admin-secret": self.admin_secret or "",
        }
        if origin:
            self._base_headers.setdefault("origin", origin)
            self._base_headers.setdefault("referer", f"{origin}/console")

        if not self.enabled:
            logger.info("Planner API disabled – missing endpoint or admin secret.")

    # ---------------------------------------------------------------------
    # Public helpers
    # ---------------------------------------------------------------------
    def create_plan(
        self,
        *,
        session_id: int,
        goal_text: str,
        plan_title: str,
    steps: Sequence[Dict[str, object]],
    ) -> Optional[PlanAPICreateResult]:
        if not self.enabled:
            return None

        tasks_payload = []
        for index, step in enumerate(steps):
            order_no = step.get("order_no") or index + 1
            description = self._compose_description(
                step.get("description"), step.get("success_criteria"), step.get("suggested_tool")
            )
            payload: Dict[str, object] = {
                "order_no": order_no,
                "title": step.get("title") or f"Step {order_no}",
                "description": description,
                "max_retries": step.get("max_retries") or self.default_max_retries,
            }
            # Remove None entries to satisfy Hasura input constraints
            tasks_payload.append({k: v for k, v in payload.items() if v is not None})

        plan_payload: Dict[str, object] = {
            "session_id": session_id,
            "goal_text": goal_text,
            "title": plan_title,
            "trigger": self.trigger,
            "priority": self.priority,
            "tasks": {"data": tasks_payload},
        }

        variables = {"objects": [plan_payload]}
        query = """
        mutation CreatePlan($objects: [planner_plans_insert_input!]!) {
          insert_planner_plans(objects: $objects) {
            returning {
              id
              title
              goal_text
              tasks(order_by: {order_no: asc}) {
                id
                order_no
                title
                description
                status
                result
                max_retries
              }
            }
          }
        }
        """
        data = self._execute(query, variables, operation_name="CreatePlan")
        if not data:
            return None

        insert_result = data.get("insert_planner_plans") or {}
        returning = insert_result.get("returning") or []
        if not returning:
            logger.warning("Planner API did not return any plan data after creation.")
            return None

        plan_data = returning[0]
        tasks = [
            PlanAPITask(
                id=task["id"],
                order_no=task.get("order_no") or index + 1,
                title=task.get("title", f"Step {index + 1}"),
                description=task.get("description"),
                status=task.get("status"),
                result=task.get("result"),
                max_retries=task.get("max_retries"),
            )
            for index, task in enumerate(plan_data.get("tasks") or [])
        ]

        return PlanAPICreateResult(
            id=plan_data["id"],
            title=plan_data.get("title"),
            goal_text=plan_data.get("goal_text"),
            tasks=tasks,
        )

    def update_task_status(
        self,
        *,
        task_id: str,
        status: str,
        result: Optional[str] = None,
    ) -> bool:
        if not (self.enabled and task_id):
            return False

        payload: Dict[str, object] = {"status": status}
        if result is not None:
            payload["result"] = result

        query = """
        mutation UpdateTaskStatus($taskId: uuid!, $changes: planner_plan_tasks_set_input!) {
          update_planner_plan_tasks_by_pk(pk_columns: {id: $taskId}, _set: $changes) {
            id
            status
            result
          }
        }
        """
        variables = {"taskId": task_id, "changes": payload}
        data = self._execute(query, variables, operation_name="UpdateTaskStatus")
        if not data:
            return False
        updated = data.get("update_planner_plan_tasks_by_pk")
        return bool(updated and updated.get("id"))

    def delete_plan(self, *, plan_id: str) -> bool:
        if not (self.enabled and plan_id):
            return False

        query = """
        mutation DeletePlan($planId: uuid!) {
          delete_planner_plans_by_pk(id: $planId) {
            id
          }
        }
        """
        variables = {"planId": plan_id}
        data = self._execute(query, variables, operation_name="DeletePlan")
        deleted = data.get("delete_planner_plans_by_pk") if data else None
        return bool(deleted and deleted.get("id"))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _execute(
        self,
        query: str,
        variables: Optional[Dict[str, object]] = None,
        *,
        operation_name: Optional[str] = None,
    ) -> Optional[Dict[str, object]]:
        if not self.enabled:
            return None

        body: Dict[str, object] = {"query": query}
        if variables is not None:
            body["variables"] = variables
        if operation_name:
            body["operationName"] = operation_name

        try:
            response = self.session.post(
                self.endpoint,
                json=body,
                headers=self._base_headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.warning("Planner API request failed: %s", exc)
            return None

        if response.status_code != 200:
            logger.warning(
                "Planner API responded with unexpected status %s: %s",
                response.status_code,
                response.text[:500],
            )
            return None

        try:
            payload = response.json()
        except ValueError:
            logger.warning("Planner API returned non-JSON payload: %s", response.text[:500])
            return None

        if "errors" in payload:
            logger.warning("Planner API returned errors: %s", payload["errors"])
            return None

        return payload.get("data")

    @staticmethod
    def _compose_description(
        description: Optional[str],
        success_criteria: Optional[str],
        suggested_tool: Optional[str],
    ) -> Optional[str]:
        parts: List[str] = []
        if description:
            parts.append(description.strip())
        if success_criteria:
            parts.append(f"Tiêu chí hoàn thành: {success_criteria.strip()}")
        if suggested_tool:
            parts.append(f"Gợi ý công cụ: {suggested_tool.strip()}")
        if not parts:
            return None
        return "\n\n".join(parts)


plan_api = PlanAPI()
