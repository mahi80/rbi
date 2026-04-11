"""ACP Framework Adapters — Translate ACP controls into framework-native mechanisms.

Supported frameworks:
  - LangGraph (langgraph.py)
  - CrewAI (crewai.py)
  - Azure AI Foundry (azure_ai.py)
  - AWS Bedrock AgentCore (bedrock_agentcore.py)
  - Microsoft Copilot Studio (copilot_studio.py)
  - Databricks Agent Framework (databricks.py)

Lazy imports — each adapter only loaded when accessed to avoid
pulling in framework-specific dependencies.
"""


def __getattr__(name: str):
    """Lazy-load adapters to avoid importing framework dependencies at package level."""
    _map = {
        "LangGraphAdapter": ".langgraph",
        "CrewAIAdapter": ".crewai",
        "AzureAIFoundryAdapter": ".azure_ai",
        "BedrockAgentCoreAdapter": ".bedrock_agentcore",
        "CopilotStudioAdapter": ".copilot_studio",
        "DatabricksAdapter": ".databricks",
    }
    if name in _map:
        import importlib
        mod = importlib.import_module(_map[name], __package__)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "LangGraphAdapter",
    "CrewAIAdapter",
    "AzureAIFoundryAdapter",
    "BedrockAgentCoreAdapter",
    "CopilotStudioAdapter",
    "DatabricksAdapter",
]
