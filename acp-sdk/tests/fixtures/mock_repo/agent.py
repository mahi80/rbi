"""Minimal mock LangGraph agent for acp_apply E2E test."""
from langgraph.graph import StateGraph


def build_agent():
    return StateGraph(dict).compile()


agent = build_agent()
