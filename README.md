# Template_Single_Agent

## Overview

**Template_Single_Agent** is a modular Python project for building single-agent assistants. The latest revision introduces explicit planning and execution layers so you can monitor, tweak, or replace each stage of the agent lifecycle with minimal friction.

## Features

- Planner layer that turns user goals into a measurable todo list
- Execution layer powered by LangChain tools (Google search, todo status lookup, …)
- Persistent todo manager with per-step status (`pending`, `in_progress`, `success`, `failed`)
- JSON chat history with optional image support
- FastAPI router exposing a simple `/ai/chat` endpoint
- Pydantic schemas for strongly typed requests and responses
- Unit tests covering the custom force-stop executor
- Optional synchronization with an external Hasura GraphQL planner API for plan storage and status updates

## Installation

### Prerequisites

- Python 3.12+
- [pip](https://pip.pypa.io/en/stable/installation/) (or Poetry if you prefer)
- (Optional) Virtual environment tool such as `venv` or `conda`

### Steps

1. **Clone the repository**

   ```bash
   git clone https://github.com/BaoBao112233/Template_Single_Agent.git
   cd Template_Single_Agent
   ```

2. **Create a virtual environment (recommended)**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies**

   ```bash
   pip install -e .
   ```

4. **Set environment variables**

   - Copy `.env.example` (if available) or create `.env` with `OPENAI_API_KEY` and other values required by `template/configs/environments.py`.
   - To enable remote plan synchronization, provide `PLAN_API_URL`, `PLAN_API_ADMIN_SECRET`, and (optionally) `PLAN_API_TRIGGER`, `PLAN_API_PRIORITY`, `PLAN_API_MAX_RETRIES`. Leave them unset to keep plans local only.

5. **Run the API server**

   ```bash
   uvicorn main:app --reload
   ```

## Project Structure

```text
main.py                  # FastAPI entry point hosting a shared agent instance
pyproject.toml           # Project configuration and dependencies
memories/                # Chat history and todo plans (JSON files)
template/
  agent/
    agent.py             # Orchestrates planner, executor, memory, and todo manager
    executor.py          # LangChain-based execution layer
    histories.py         # Persistent chat-memory helper
    planner.py           # Planner layer returning structured todo plans
    prompts.py           # Prompt templates for each layer
    todo_manager.py      # CRUD helpers for todo plans
    tools/
      search.py          # Google search tool implementation
      USE_MANUAL.md      # Tool usage manual
  configs/
    environments.py      # Environment configuration via pydantic-settings
  router/
    v1/
      ai.py              # `/ai/chat` router with cached agent instance
  schemas/
    model.py             # ChatRequest & ChatResponse models
    tweets.py            # Example tweet-related schemas
test_folder/
  test_force_stop.py     # Unit test for the custom force-stop executor
README.md                # Project documentation
```

## Usage

1. **Interact with the chatbot**

    - Send a POST request to `/ai/chat` with a `ChatRequest` payload.
    - The agent records the message, generates a todo plan if needed, executes each step, and returns a Vietnamese summary that includes statuses for every task.
    - When remote synchronization is enabled, responses also include the remote plan identifier and status pulled from Hasura.

1. **How planning/execution works**

    - The planner layer (`template/agent/planner.py`) prompts the LLM to create up to `max_plan_steps` tasks with clearly measurable outcomes.
    - The todo manager (`template/agent/todo_manager.py`) persists the plan under `memories/todos/` so progress survives server restarts.
    - If `PLAN_API_URL` is configured, the todo manager mirrors plan and task updates to the Hasura backend, keeping both sources consistent.
    - The execution layer (`template/agent/executor.py`) uses LangChain tools—currently Google search and plan inspection—to fulfill each step sequentially. Results are written back to the todo manager with timestamps.

1. **Extending the system**

    - Register additional tools inside `template/agent/agent.py` and implement them under `template/agent/tools/`.
    - Customize prompts in `template/agent/prompts.py` to steer the planner or executor behaviour.
    - Swap out persistence logic by editing `template/agent/todo_manager.py` (e.g., use a database instead of JSON).

1. **Configuration**

    - Environment variables flow through `template/configs/environments.py`. Set `ENV` to load `.env.<ENV>` files automatically.

1. **Testing**

    ```bash
    pytest
    ```

    The included tests focus on verifying that the custom executor halts when a tool requests a force stop.

## Architecture Highlights

- **Agent (`template/agent/agent.py`)**: High-level orchestrator exposing helper methods such as `_create_plan` and `_execute_plan` so you can instrument or subclass individual layers.
- **Planner (`template/agent/planner.py`)**: Generates `TodoPlanSchema` objects using structured LLM output.
- **Executor (`template/agent/executor.py`)**: Wraps an OpenAI Functions agent that calls tools and expects a JSON report describing success/failure.
- **Todo Manager (`template/agent/todo_manager.py`)**: Stores plans per `(session_id, user_id)` pair, updates statuses, and keeps timestamps for auditing.
- **Router (`template/router/v1/ai.py`)**: Instantiates a cached agent and exposes it via FastAPI.

## Contributing

1. Fork the repository.
2. Create a feature branch.
3. Run `pytest` and ensure all tests pass.
4. Submit a pull request with a clear summary of your changes.

## License

Specify your license here (e.g., MIT, Apache 2.0).

## Contact

For questions or support, contact [BaoBao112233](mailto:kevinbao15072002@gmail.com).
