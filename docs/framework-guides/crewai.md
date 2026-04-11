# CrewAI Integration Guide

## Installation

```bash
pip install -e "./acp-sdk[crewai]"
```

## 1-Line Integration (Recommended)

```python
from acp import govern

crew = Crew(agents=[researcher, writer], tasks=[task1, task2])
crew = govern(crew, "my-crew", bu="hindalco", budget=2.0)  # Done. All agent tools governed.
result = crew.kickoff()
```

Auto-detects CrewAI, wraps all agent tools, enforces max_iter, tracks cost per tool call.

## Advanced Integration (Per-Tool Control)

```python
from acp import ACPConfig, ACPGuard
from acp.adapters.crewai import CrewAIAdapter

guard = ACPGuard(ACPConfig(agent_name="my-crew"))
adapter = CrewAIAdapter(guard)

agent_config = adapter.get_agent_config()
# {"max_iter": 15, "verbose": True, "allow_delegation": True, "memory": True, ...}

task_config = adapter.get_task_config(supervised=True)
# {"human_input": True, "output_json": True}
```

## Guarded Tools

```python
@adapter.guarded_tool
def search_database(query: str) -> dict:
    return db.search(query)

# Use with CrewAI Agent
from crewai import Agent, Task, Crew

agent = Agent(
    role="Procurement Analyst",
    goal="Find best suppliers",
    tools=[search_database],
    **adapter.get_agent_config(),
)

task = Task(
    description="Find suppliers for aluminium sheets",
    agent=agent,
    **adapter.get_task_config(),
    callback=adapter.task_callback,
)

crew = Crew(agents=[agent], tasks=[task])
result = crew.kickoff()
```
