from functools import lru_cache

from fastapi import APIRouter, Depends

from template.agent.agent import Agent
from template.configs.environments import env
from template.schemas.model import ChatRequest, ChatResponse


Router = APIRouter(prefix="/ai", tags=["Chatbot"])


@lru_cache
def get_agent_instance() -> Agent:
    return Agent(api_key=env.OPENAI_API_KEY)


@Router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, agent: Agent = Depends(get_agent_instance)) -> ChatResponse:
    return agent.chat(request)