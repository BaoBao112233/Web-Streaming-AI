from __future__ import annotations

from typing import List, Optional

from langchain.prompts import ChatPromptTemplate
from langchain_core.language_models import BaseLanguageModel
from pydantic import BaseModel, Field

from template.agent.prompts import PLANNER_SYSTEM_PROMPT


class TodoStepSchema(BaseModel):
    title: str = Field(..., description="Short summary of the action to perform")
    description: str = Field(..., description="Concrete instructions for the step")
    suggested_tool: Optional[str] = Field(
        default=None, description="Name of the preferred tool (e.g. google_search)"
    )
    success_criteria: str = Field(
        ..., description="Objective criteria that indicate the step is complete"
    )


class TodoPlanSchema(BaseModel):
    goal: str
    steps: List[TodoStepSchema]


class TodoPlanner:
    """LLM-backed planner that converts a goal into a todo list."""

    def __init__(self, llm: BaseLanguageModel, max_steps: int = 6):
        self.llm = llm
        self.max_steps = max_steps
        system_prompt = PLANNER_SYSTEM_PROMPT.format(max_steps=max_steps)
        self.prompt = ChatPromptTemplate.from_messages(
            [
                ("system", system_prompt),
                (
                    "human",
                    "Goal: {goal}\nAdditional context: {context}\nMax steps: {max_steps}",
                ),
            ]
        )
        self.chain = self.prompt | self.llm.with_structured_output(TodoPlanSchema)

    def plan(self, goal: str, context: str = "") -> TodoPlanSchema:
        plan = self.chain.invoke({"goal": goal, "context": context or "None", "max_steps": self.max_steps})
        if len(plan.steps) > self.max_steps:
            plan.steps = plan.steps[: self.max_steps]
        return plan
