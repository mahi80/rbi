"""NiveshJAI — AI Investment Advisory Agent (LangGraph + Ollama).

LangGraph agent with 6 investment tools + ACP governance.
Uses Ollama (qwen2.5:1.5b) for local LLM inference — no API key needed.
govern() auto-applied by acp-apply scanner.
"""

from __future__ import annotations

import json
import operator
import os
from typing import Annotated, TypedDict

from langgraph.graph import StateGraph, END
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langchain_ollama import ChatOllama

from acp import govern

# Local LLM via Ollama — runs in a container, no API key
LLM = ChatOllama(
    model=os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b"),
    base_url=os.environ.get("OLLAMA_HOST", "http://ollama:11434"),
    temperature=0.3,
)
from tools import (
    get_market_data,
    analyze_portfolio,
    assess_risk,
    recommend_investment,
    execute_transaction,
    verify_kyc,
)


# ── State ──

class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]
    tool_results: dict
    next_action: str


# ── Tool Router ──

TOOL_MAP = {
    "get_market_data": get_market_data,
    "analyze_portfolio": analyze_portfolio,
    "assess_risk": assess_risk,
    "recommend_investment": recommend_investment,
    "execute_transaction": execute_transaction,
    "verify_kyc": verify_kyc,
}

TOOL_KEYWORDS = {
    "market": "get_market_data",
    "nifty": "get_market_data",
    "sensex": "get_market_data",
    "stock": "get_market_data",
    "price": "get_market_data",
    "portfolio": "analyze_portfolio",
    "holdings": "analyze_portfolio",
    "investment": "analyze_portfolio",
    "risk": "assess_risk",
    "profile": "assess_risk",
    "recommend": "recommend_investment",
    "suggest": "recommend_investment",
    "advice": "recommend_investment",
    "sip": "recommend_investment",
    "buy": "execute_transaction",
    "sell": "execute_transaction",
    "transaction": "execute_transaction",
    "execute": "execute_transaction",
    "kyc": "verify_kyc",
    "pan": "verify_kyc",
    "verify": "verify_kyc",
}


# ── Nodes ──

def router_node(state: AgentState) -> AgentState:
    """Route user query to the appropriate tool based on keywords."""
    last_msg = state["messages"][-1].content.lower()

    tool_name = "recommend_investment"  # default
    for keyword, tool in TOOL_KEYWORDS.items():
        if keyword in last_msg:
            tool_name = tool
            break

    return {"messages": [], "tool_results": {}, "next_action": tool_name}


def market_data_node(state: AgentState) -> AgentState:
    """Fetch market data for a symbol."""
    query = state["messages"][-1].content if state["messages"] else ""
    # Extract symbol from query
    symbol = "NIFTY50"
    for sym in ["NIFTY50", "SENSEX", "HDFCBANK", "RELIANCE", "TCS", "INFY", "ICICIBANK", "SBIN", "BHARTIARTL", "AXISBANK"]:
        if sym.lower() in query.lower():
            symbol = sym
            break
    result = get_market_data(symbol)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def portfolio_node(state: AgentState) -> AgentState:
    """Analyze customer portfolio."""
    query = state["messages"][-1].content if state["messages"] else ""
    customer_id = "CUST001"
    for cid in ["CUST001", "CUST002"]:
        if cid.lower() in query.lower():
            customer_id = cid
            break
    result = analyze_portfolio(customer_id)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def risk_node(state: AgentState) -> AgentState:
    """Assess customer risk profile."""
    query = state["messages"][-1].content if state["messages"] else ""
    customer_id = "CUST001"
    for cid in ["CUST001", "CUST002"]:
        if cid.lower() in query.lower():
            customer_id = cid
            break
    result = assess_risk(customer_id)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def recommend_node(state: AgentState) -> AgentState:
    """Generate investment recommendations."""
    query = state["messages"][-1].content if state["messages"] else ""
    amount = 100000
    risk_profile = "moderate"
    for word in query.split():
        try:
            num = float(word.replace(",", "").replace("₹", ""))
            if num > 100:
                amount = num
        except ValueError:
            pass
    for profile in ["conservative", "moderate", "aggressive"]:
        if profile in query.lower():
            risk_profile = profile
            break
    result = recommend_investment(amount, risk_profile)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def transaction_node(state: AgentState) -> AgentState:
    """Execute an investment transaction."""
    query = state["messages"][-1].content if state["messages"] else ""
    action = "BUY"
    if "sell" in query.lower():
        action = "SELL"
    result = execute_transaction("CUST001", action, "SBI Bluechip Fund", 50000)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def kyc_node(state: AgentState) -> AgentState:
    """Verify customer KYC."""
    query = state["messages"][-1].content if state["messages"] else ""
    pan = "ABCPK1234A"
    words = query.upper().split()
    for w in words:
        if len(w) == 10 and w[:5].isalpha() and w[5:9].isdigit() and w[9].isalpha():
            pan = w
            break
    result = verify_kyc(pan)
    return {"messages": [AIMessage(content=json.dumps(result, indent=2))], "tool_results": result, "next_action": ""}


def summarize_node(state: AgentState) -> AgentState:
    """Use Ollama LLM to generate a natural language response from tool results."""
    tool_output = state["messages"][-1].content if state["messages"] else "{}"
    user_query = state["messages"][0].content if len(state["messages"]) > 1 else "investment query"
    try:
        prompt = (
            f"You are NiveshJAI, an AI investment advisor for Indian markets. "
            f"The user asked: '{user_query}'\n\n"
            f"Tool returned this data:\n{tool_output[:500]}\n\n"
            f"Give a brief, helpful response in 2-3 sentences. Be specific with numbers."
        )
        response = LLM.invoke([HumanMessage(content=prompt)])
        return {"messages": [AIMessage(content=response.content)], "tool_results": state["tool_results"], "next_action": ""}
    except Exception as e:
        # Fallback to raw tool output if LLM unavailable
        return {"messages": [AIMessage(content=f"[LLM offline — raw data] {tool_output[:300]}")], "tool_results": state["tool_results"], "next_action": ""}


def route_to_tool(state: AgentState) -> str:
    """Conditional edge: route to the selected tool node."""
    action = state.get("next_action", "recommend")
    node_map = {
        "get_market_data": "market_data",
        "analyze_portfolio": "portfolio",
        "assess_risk": "risk",
        "recommend_investment": "recommend",
        "execute_transaction": "transaction",
        "verify_kyc": "kyc",
    }
    return node_map.get(action, "recommend")


# ── Build Graph ──

def build_agent():
    """Build the NiveshJAI LangGraph agent."""
    graph = StateGraph(AgentState)

    # Add nodes
    graph.add_node("router", router_node)
    graph.add_node("market_data", market_data_node)
    graph.add_node("portfolio", portfolio_node)
    graph.add_node("risk", risk_node)
    graph.add_node("recommend", recommend_node)
    graph.add_node("transaction", transaction_node)
    graph.add_node("kyc", kyc_node)
    graph.add_node("summarize", summarize_node)

    # Set entry point
    graph.set_entry_point("router")

    # Conditional routing from router to tool nodes
    graph.add_conditional_edges("router", route_to_tool, {
        "market_data": "market_data",
        "portfolio": "portfolio",
        "risk": "risk",
        "recommend": "recommend",
        "transaction": "transaction",
        "kyc": "kyc",
    })

    # All tool nodes → summarize → END
    for node in ["market_data", "portfolio", "risk", "recommend", "transaction", "kyc"]:
        graph.add_edge(node, "summarize")
    graph.add_edge("summarize", END)

    # Compile
    compiled = graph.compile()
    compiled = govern(
        compiled, "niveshai-advisor",
        bu="sbi-wealth",
        process_name="investment-advisory",
        process_type="customer-facing",
        budget=2.0,
    )

    return compiled


if __name__ == "__main__":
    agent = build_agent()
    # Quick test
    result = agent.invoke({
        "messages": [HumanMessage(content="What is the current NIFTY price?")],
        "tool_results": {},
        "next_action": "",
    })
    print("Query: What is the current NIFTY price?")
    print("Response:", result["messages"][-1].content[:200])
