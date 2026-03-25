import os
import json
import logging
import time
from datetime import datetime
from typing import List, Optional

from langchain_openai import ChatOpenAI
from langchain.tools import StructuredTool
from langchain.agents import AgentExecutor
from langchain.agents.openai_functions_agent.base import OpenAIFunctionsAgent
from langchain_core.agents import AgentFinish
from langchain_core.utils.input import get_color_mapping
from pydantic import BaseModel, Field

from template.configs.environments import get_environment_variables
from template.schemas.model import ChatRequest, ChatResponse
from template.agent.executor import ExecutionResult, TodoExecutor
from template.agent.histories import ImageSupportChatHistory
from template.agent.planner import TodoPlanner
from template.agent.prompts import SYSTEM_PROMPT
from template.agent.todo_manager import TodoItem, TodoStatus, todo_manager
from template.agent.tools.search import google_search

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

env = get_environment_variables()

os.environ["OPENAI_API_KEY"] = env.OPENAI_API_KEY

memories = {}


class TodoStatusArgs(BaseModel):
    session_id: int = Field(..., description="ID của phiên hội thoại hiện tại")
    user_id: int = Field(..., description="ID người dùng đang tương tác")


def _status_badge(status: TodoStatus) -> str:
    mapping = {
        TodoStatus.PENDING: "⏳",
        TodoStatus.IN_PROGRESS: "🔄",
        TodoStatus.SUCCESS: "✅",
        TodoStatus.FAILED: "❌",
    }
    return mapping.get(status, "•")


def get_todo_status_tool(session_id: int, user_id: int) -> str:
    plan = todo_manager.get_plan(session_id, user_id)
    if not plan:
        return "Chưa có kế hoạch nào cho phiên này. Hãy tạo plan mới trước khi kiểm tra trạng thái."

    lines = [f"🎯 Mục tiêu: {plan.goal}", "Tiến độ hiện tại:"]
    for step in plan.steps:
        badge = _status_badge(step.status)
        detail = step.result or step.success_criteria or "Chưa có kết quả."
        lines.append(f"{badge} Bước {step.id}: {step.title} — {step.status.value}")
        lines.append(f"   ➥ {detail}")
    return "\n".join(lines)

def _init_memories(session_id: int , user_id: int):
    try:

        memory = _get_memory(session_id, user_id)
        memory.clear()
        key = str(session_id) + "_" + str(user_id)

        os.makedirs("memories", exist_ok=True)
        file_path = f"memories/chat_history_{key}.json"
        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted old file: {file_path}")

        with open(file_path, "w") as f:
            json.dump([{
                "type": "human",
                "data": {
                    "content": f"your user id is {user_id}",
                    "additional_kwargs": {},
                    "response_metadata": {},
                    "type": "human",
                    "name": None,
                    "id": None,
                    "example": False
                }
            }], f)
            logger.info(f"Created new file: {file_path}")


    except Exception as e:
        logger.error(f"Error processing file: {str(e)}", exc_info=True)
        import traceback
        traceback.print_exc()
        return f"Error processing file: {str(e)}"
    

def _get_memory(session_id: int, user_id: int) -> ImageSupportChatHistory:
    """Get or create memory for a session"""
    session_key = str(session_id) + "_" + str(user_id)
    if session_key not in memories:
        # Create directory if it doesn't exist
        os.makedirs("memories", exist_ok=True)
        memories[session_key] = ImageSupportChatHistory(f"memories/chat_history_{session_key}.json")
        
        # Initialize with user ID if it's a new session
        if not os.path.exists(f"memories/chat_history_{session_key}.json"):
            memories[session_key].add_ai_message(f"your user id is {user_id}")

    return memories[session_key]


class EarlyStopAgentExecutor(AgentExecutor):
    """AgentExecutor that halts when any tool signals force stop."""

    @staticmethod
    def _extract_stop_payload(candidate):
        if isinstance(candidate, dict) and candidate.get("_FORCE_STOP_AGENT"):
            return candidate

        if isinstance(candidate, str):
            try:
                parsed = json.loads(candidate)
            except Exception:
                return None
            if isinstance(parsed, dict) and parsed.get("_FORCE_STOP_AGENT"):
                return parsed
        return None

    def _call(self, inputs, run_manager=None):
        name_to_tool_map = {tool.name: tool for tool in self.tools}
        color_mapping = get_color_mapping(
            [tool.name for tool in self.tools], excluded_colors=["green", "red"]
        )
        intermediate_steps = []
        iterations = 0
        time_elapsed = 0.0
        start_time = time.time()

        while self._should_continue(iterations, time_elapsed):
            next_step_output = self._take_next_step(
                name_to_tool_map,
                color_mapping,
                inputs,
                intermediate_steps,
                run_manager=run_manager,
            )

            if isinstance(next_step_output, AgentFinish):
                payload = self._extract_stop_payload(next_step_output.return_values)
                if payload:
                    logger.info("Force stopping agent after tool signaled completion")
                    return payload
                return self._return(
                    next_step_output, intermediate_steps, run_manager=run_manager
                )

            for _, observation in next_step_output:
                payload = self._extract_stop_payload(observation)
                if payload:
                    logger.info("Force stopping agent after tool signaled completion")
                    return payload

            intermediate_steps.extend(next_step_output)

            if len(next_step_output) == 1:
                next_step_action = next_step_output[0]
                tool_return = self._get_tool_return(next_step_action)
                if tool_return is not None:
                    payload = self._extract_stop_payload(tool_return.return_values)
                    if payload:
                        logger.info("Force stopping agent after tool signaled completion")
                        return payload
                    return self._return(
                        tool_return, intermediate_steps, run_manager=run_manager
                    )

            iterations += 1
            time_elapsed = time.time() - start_time

        output = self._action_agent.return_stopped_response(
            self.early_stopping_method, intermediate_steps, **inputs
        )
        payload = self._extract_stop_payload(output.return_values)
        if payload:
            logger.info("Force stopping agent after tool signaled completion")
            return payload
        return self._return(output, intermediate_steps, run_manager=run_manager)


class Agent:
    """Planner-executor agent that creates a todo list and executes each step sequentially."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        prompt: str = SYSTEM_PROMPT,
        temperature: float = 0.2,
        max_plan_steps: int = 6,
    ):
        self.model = model
        self.prompt = prompt
        self.temperature = temperature
        self.max_plan_steps = max_plan_steps

        self.planner_llm = ChatOpenAI(model=model, temperature=0.1, api_key=api_key)
        self.executor_llm = ChatOpenAI(model=model, temperature=0.0, api_key=api_key)

        self.tools = [
            StructuredTool.from_function(
                func=google_search,
                name="google_search",
                description="Tra cứu thông tin mới nhất trên Internet. Đầu vào JSON: {\"query\": \"<nội dung cần tìm>\"}.",
            ),
            StructuredTool.from_function(
                func=get_todo_status_tool,
                name="get_todo_status",
                description=(
                    "Lấy trạng thái todo list hiện tại cho một phiên cụ thể. "
                    "Đầu vào JSON: {\"session_id\": <int>, \"user_id\": <int>}"
                ),
                args_schema=TodoStatusArgs,
            ),
        ]

        self.planner = TodoPlanner(llm=self.planner_llm, max_steps=self.max_plan_steps)
        self.executor = TodoExecutor(llm=self.executor_llm, tools=self.tools, max_iterations=4)
        self.default_session_id = 0

    def _record_user_message(self, memory: ImageSupportChatHistory, request: ChatRequest) -> None:
        if request.user_image:
            memory.add_user_message(request.message, request.user_image)
        else:
            memory.add_user_message(request.message)

    @staticmethod
    def _should_reset_plan(message: str) -> bool:
        normalized = message.strip().lower()
        reset_keywords = ["reset plan", "xóa kế hoạch", "làm lại", "bắt đầu lại", "clear plan"]
        return any(keyword in normalized for keyword in reset_keywords)

    @staticmethod
    def _history_to_text(history: ImageSupportChatHistory, limit: int = 6) -> str:
        chunks: List[str] = []
        for msg in history.messages[-limit:]:
            content = msg.content
            if isinstance(content, list):
                text_parts = [piece.get("text", "") for piece in content if isinstance(piece, dict) and piece.get("type") == "text"]
                content = " ".join(text_parts)
            role = "Người dùng" if getattr(msg, "type", "") == "human" else "Trợ lý"
            chunks.append(f"{role}: {content}")
        return "\n".join(chunks)

    @staticmethod
    def _should_create_new_plan(plan, message: str) -> bool:
        if plan is None:
            return True
        normalized = message.strip().lower()
        if Agent._should_reset_plan(normalized):
            return True
        if all(step.status == TodoStatus.SUCCESS for step in plan.steps):
            return True
        if normalized.startswith("tôi muốn") and normalized != plan.goal.strip().lower():
            return True
        return False

    def _create_plan(self, request: ChatRequest, memory: ImageSupportChatHistory):
        context = self._history_to_text(memory)
        plan_schema = self.planner.plan(goal=request.message, context=context)
        if not plan_schema.steps:
            default_step = TodoItem(
                id=1,
                title="Thu thập thêm thông tin",
                description="Hỏi người dùng để làm rõ yêu cầu trước khi tiếp tục.",
                suggested_tool=None,
                success_criteria="Người dùng cung cấp chi tiết cần thiết.",
                max_retries=env.PLAN_API_MAX_RETRIES,
            )
            steps = [default_step]
        else:
            steps = [
                TodoItem(
                    id=index + 1,
                    title=step.title,
                    description=step.description,
                    suggested_tool=step.suggested_tool,
                    success_criteria=step.success_criteria,
                    max_retries=env.PLAN_API_MAX_RETRIES,
                )
                for index, step in enumerate(plan_schema.steps)
            ]
        return todo_manager.create_plan(
            session_id=request.session_id,
            user_id=request.user_id,
            goal=plan_schema.goal,
            steps=steps,
        )

    @staticmethod
    def _build_previous_summaries(steps: List[TodoItem], current_step_id: int, latest_user_input: str) -> str:
        snippets: List[str] = []
        for step in steps:
            if step.id >= current_step_id:
                break
            if step.result:
                snippets.append(f"Bước {step.id}: {step.result}")
            elif step.status == TodoStatus.SUCCESS:
                snippets.append(f"Bước {step.id}: hoàn thành nhưng chưa có tóm tắt chi tiết.")
        if latest_user_input:
            snippets.append(f"Ghi chú người dùng mới nhất: {latest_user_input}")
        return "\n".join(snippets) if snippets else "Chưa có bước nào hoàn thành trước đó."

    @staticmethod
    def _next_step(steps: List[TodoItem]) -> Optional[TodoItem]:
        for step in steps:
            if step.status in (TodoStatus.PENDING, TodoStatus.IN_PROGRESS):
                return step
        for step in steps:
            if step.status == TodoStatus.FAILED:
                return step
        return None

    @staticmethod
    def _format_response(plan, execution_logs: List[str], plan_created: bool) -> str:
        header = "🆕 Đã tạo kế hoạch mới." if plan_created else "📌 Đã cập nhật tiến độ kế hoạch."
        parts = [header, f"🎯 Mục tiêu: {plan.goal}"]
        if execution_logs:
            parts.append("Nhật ký thực thi:")
            parts.extend(f"- {log}" for log in execution_logs)
        parts.append("Bảng trạng thái các bước:")
        for step in plan.steps:
            badge = _status_badge(step.status)
            parts.append(f"{badge} Bước {step.id}: {step.title} ({step.status.value})")
            detail = step.result or step.success_criteria or "Đang chờ cập nhật."
            parts.append(f"   ➥ {detail}")
        next_step = Agent._next_step(plan.steps)
        if next_step and next_step.status != TodoStatus.SUCCESS:
            parts.append(
                f"➡️ Bước tiếp theo đề xuất: {next_step.title} (trạng thái: {next_step.status.value})."
            )
        else:
            parts.append("🌟 Tất cả các bước đã hoàn thành. Bạn có thể bắt đầu mục tiêu mới nếu muốn!")
        return "\n".join(parts)

    def _execute_plan(self, plan, request: ChatRequest) -> List[str]:
        execution_logs: List[str] = []
        for step in plan.steps:
            if step.status == TodoStatus.SUCCESS:
                continue

            todo_manager.mark_in_progress(request.session_id, request.user_id, step.id)

            previous_summaries = self._build_previous_summaries(
                plan.steps, step.id, latest_user_input=request.message
            )

            result: ExecutionResult = self.executor.run_step(
                goal=plan.goal,
                step_id=step.id,
                step_title=step.title,
                step_description=step.description,
                suggested_tool=step.suggested_tool,
                success_criteria=step.success_criteria,
                previous_summaries=previous_summaries,
            )

            if isinstance(result.summary, str):
                summary = result.summary.strip()
            elif result.summary is None:
                summary = ""
            else:
                summary = str(result.summary)
            if not summary:
                summary = "Không có báo cáo kết quả."
            if result.evidence:
                evidence_note = "; ".join(result.evidence)
                summary = f"{summary} | Nguồn: {evidence_note}"

            status = (result.status or "failed").lower()
            if status in {"success", "completed", "done"}:
                todo_manager.mark_success(
                    request.session_id,
                    request.user_id,
                    step.id,
                    result=summary,
                )
                execution_logs.append(f"✅ Hoàn thành bước {step.id}: {summary}")
                continue

            if status in {"failed", "error"}:
                todo_manager.mark_failed(
                    request.session_id,
                    request.user_id,
                    step.id,
                    result=summary,
                )
                execution_logs.append(f"❌ Bước {step.id} gặp lỗi: {summary}")
                break

            todo_manager.mark_pending(
                request.session_id,
                request.user_id,
                step.id,
                result=summary,
            )
            execution_logs.append(f"⏳ Bước {step.id} cần thêm thông tin: {summary}")
            break

        return execution_logs

    def chat(self, request: ChatRequest) -> ChatResponse:
        try:
            memory = _get_memory(session_id=request.session_id, user_id=request.user_id)
            self._record_user_message(memory, request)

            if self._should_reset_plan(request.message):
                todo_manager.clear_plan(request.session_id, request.user_id)

            plan = todo_manager.get_plan(request.session_id, request.user_id)
            plan_created = False

            if self._should_create_new_plan(plan, request.message):
                plan = self._create_plan(request, memory)
                plan_created = True

            if not plan:
                raise ValueError("Không thể tạo kế hoạch cho yêu cầu hiện tại.")

            execution_logs = self._execute_plan(plan, request)
            updated_plan = todo_manager.get_plan(request.session_id, request.user_id)
            if updated_plan:
                plan = updated_plan

            response_text = self._format_response(plan, execution_logs, plan_created)
            memory.add_ai_message(response_text)

            return ChatResponse(response=response_text, tweet_id=request.tweet_id)

        except Exception as e:
            logger.error(f"Error processing message: {str(e)}", exc_info=True)
            return ChatResponse(
                response="Xin lỗi, tôi gặp lỗi khi xử lý yêu cầu. Bạn vui lòng thử lại sau nhé.",
                error_status="error",
            )

if __name__ == "__main__":
    from template.configs.environments import env
    api_key = env.OPENAI_API_KEY 
    prompt = "You are XSol, a helpful assisstant."
    agent = Agent(api_key=api_key, prompt=prompt)

    user_id = 32
    session_id = 0

    messages = [
        "buy 0.001 sol token for 2zMMhcVQEXDtdE6vsFS7S7D5oUodfJHE8vd1gnBouauv",
        "0.001 sol",
        "yes",
        "sell 36 token 8yxD7uSEyEKpJqaSiunworBFzirAsRXKNjD2X1mdbonk",
        "36",
        "ok",
    ]

    for i in range(len(messages)):
        request = ChatRequest(
            user_id=user_id,
            session_id=session_id,
            message=messages[i]
        )
        response = agent.chat(request)
        print(response.response)
