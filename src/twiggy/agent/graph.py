from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from twiggy.agent.nodes import (
    AgentContext,
    AgentState,
    act_node,
    confirm,
    parse_intent,
    place,
    reply,
    route_after_act,
    route_after_confirm,
    route_after_slots,
    slot_check,
)


def create_agent_graph(checkpointer: BaseCheckpointSaver | None = None):
    builder = StateGraph(AgentState, context_schema=AgentContext)
    builder.add_node("parse_intent", parse_intent)
    builder.add_node("slot_check", slot_check)
    builder.add_node("act", act_node)
    builder.add_node("confirm", confirm)
    builder.add_node("place", place)
    builder.add_node("reply", reply)
    builder.set_entry_point("parse_intent")
    builder.add_edge("parse_intent", "slot_check")
    builder.add_conditional_edges("slot_check", route_after_slots)
    builder.add_conditional_edges("act", route_after_act)
    builder.add_conditional_edges("confirm", route_after_confirm)
    builder.add_edge("place", "reply")
    builder.add_edge("reply", END)
    return builder.compile(checkpointer=checkpointer or MemorySaver())


agent_graph = create_agent_graph()