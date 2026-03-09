from langgraph.graph import StateGraph, END

from backend.state import AgentState
from backend.nodes.planner import planner_node
from backend.nodes.searcher import searcher_node
from backend.nodes.scraper import scraper_node
from backend.nodes.verifier import verifier_node
from backend.nodes.cop import cop_node, cop_router
from backend.nodes.corrector import corrector_node
from backend.nodes.reporter import reporter_node


def build_graph() -> StateGraph:
    """Build and return the LangGraph StateGraph for the Deep Search Agent."""
    workflow = StateGraph(AgentState)

    # Add all nodes
    workflow.add_node("planner", planner_node)
    workflow.add_node("searcher", searcher_node)
    workflow.add_node("scraper", scraper_node)
    workflow.add_node("verifier", verifier_node)
    workflow.add_node("cop", cop_node)
    workflow.add_node("corrector", corrector_node)
    workflow.add_node("reporter", reporter_node)

    # Set entry point
    workflow.set_entry_point("planner")

    # Linear edges: planner → searcher → scraper → verifier → cop
    workflow.add_edge("planner", "searcher")
    workflow.add_edge("searcher", "scraper")
    workflow.add_edge("scraper", "verifier")
    workflow.add_edge("verifier", "cop")

    # Conditional edges from cop
    workflow.add_conditional_edges(
        "cop",
        cop_router,
        {
            "searcher": "searcher",
            "corrector": "corrector",
            "reporter": "reporter"
        }
    )

    # Corrector loops back to scraper (to scrape newly found URLs)
    workflow.add_edge("corrector", "scraper")

    # Reporter is the terminal node
    workflow.add_edge("reporter", END)

    return workflow.compile()


# Compiled graph instance
graph = build_graph()
