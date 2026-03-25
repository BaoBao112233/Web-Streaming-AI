from __future__ import annotations

import json
from dataclasses import dataclass
from typing import List, Optional

from langchain.agents import AgentExecutor
from langchain.agents.openai_functions_agent.base import OpenAIFunctionsAgent
from langchain.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain.tools import BaseTool

from template.agent.prompts import EXECUTOR_SYSTEM_PROMPT


@dataclass
class ExecutionResult:
    status: str
    summary: str
    raw_output: str
    evidence: Optional[List[str]] = None


class TodoExecutor:
    """Execute todo steps using a tools-enabled LangChain agent."""

    def __init__(
        self,
        llm,
        tools: List[BaseTool],
        max_iterations: int = 4,
    ):
        self.llm = llm
        self.tools = tools
        self.max_iterations = max_iterations
        self.prompt = ChatPromptTemplate.from_messages(
            [
                ("system", EXECUTOR_SYSTEM_PROMPT),
                (
                    "human",
                    [
                        {
                            "type": "text",
                            "text": (
                                "Overall goal: {goal}\n"
                                "Current step #{step_id}: {step_title}\n"
                                "Description: {step_description}\n"
                                "Suggested tool: {suggested_tool}\n"
                                "Success criteria: {success_criteria}\n"
                                "Previous step summaries: {previous_summaries}\n"
                                "Respond with your reasoning, calling tools as needed before you produce the final JSON response."
                            ),
                        }
                    ],
                ),
                MessagesPlaceholder(variable_name="agent_scratchpad"),
            ]
        )

    def _build_executor(self) -> AgentExecutor:
        agent = OpenAIFunctionsAgent(llm=self.llm, tools=self.tools, prompt=self.prompt)
        executor = AgentExecutor(
            agent=agent,
            tools=self.tools,
            verbose=False,
            handle_parsing_errors=True,
            max_iterations=self.max_iterations,
        )
        return executor

    @staticmethod
    def _parse_output(raw: str) -> ExecutionResult:
        text = raw.strip()
        candidate = text
        if text.startswith("```") and text.endswith("```"):
            candidate = text.strip("`\n")
        try:
            data = json.loads(candidate)
            status = data.get("status", "failed").lower()
            summary = data.get("summary") or data.get("message") or raw
            evidence = data.get("evidence")
            if isinstance(evidence, str):
                evidence = [evidence]
            return ExecutionResult(status=status, summary=summary, raw_output=raw, evidence=evidence)
        except json.JSONDecodeError:
            return ExecutionResult(status="failed", summary=raw, raw_output=raw)

    def run_step(
        self,
        goal: str,
        step_id: int,
        step_title: str,
        step_description: str,
        suggested_tool: Optional[str],
        success_criteria: Optional[str],
        previous_summaries: str,
    ) -> ExecutionResult:
        executor = self._build_executor()
        success_criteria = success_criteria or "Use your judgement to verify completion."
        suggested_tool = suggested_tool or "Use whichever tool helps the most."
        run_input = {
            "goal": goal,
            "step_id": step_id,
            "step_title": step_title,
            "step_description": step_description,
            "suggested_tool": suggested_tool,
            "success_criteria": success_criteria,
            "previous_summaries": previous_summaries or "No previous steps completed yet.",
            "input": "Execute the assigned task and provide a JSON summary when done.",
        }
        response = executor.invoke(run_input)
        raw_output = response.get("output", "") if isinstance(response, dict) else str(response)
        if isinstance(raw_output, dict):
            raw_output = json.dumps(raw_output)
        return self._parse_output(raw_output)
