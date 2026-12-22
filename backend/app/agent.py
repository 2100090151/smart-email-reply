"""The LangGraph agent.

triage -> retrieve <-> grade -> draft <-> check -> review (pauses for a person) -> send
The model has no tools and never picks the recipient. Only the review step can lead to send.
"""
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .brain import Brain

MAX_SEARCHES = 3
MAX_REDRAFTS = 1


class State(TypedDict, total=False):
    user_id: int
    email_id: int
    forced: bool
    email: dict
    style: dict
    category: str
    summary: str
    needs_reply: bool
    query: str
    tried: list[str]
    passages: list[dict]
    draft: str
    feedback: str
    redrafts: int
    concerns: list[str]
    steps: list[str]
    send_error: str
    outcome: str


def build_graph(brain: Callable[[int], Brain], search: Callable, send: Callable, checkpointer):
    def triage(s: State):
        t = brain(s["user_id"]).triage(s["email"])
        reply = t.needs_reply or s["forced"]
        return {"category": t.category, "summary": t.summary, "needs_reply": reply, "query": t.search_query,
                "tried": [], "passages": [], "redrafts": 0, "draft": "", "feedback": "",
                "outcome": "" if reply else "skipped",
                "steps": [f"Sorted as {t.category}: {'needs a reply' if reply else 'no reply needed'}"]}

    def retrieve(s: State):
        hits = search(s["user_id"], s["query"])
        seen = {p["id"] for p in s["passages"]}
        return {"passages": s["passages"] + [h for h in hits if h["id"] not in seen], "tried": s["tried"] + [s["query"]],
                "steps": s["steps"] + [f"Searched your documents for “{s['query']}”: {len(hits)} found"]}

    def grade(s: State) -> Command:
        g = brain(s["user_id"]).grade(s["email"], s["passages"], s["tried"])
        keep = [p for p in s["passages"] if p["id"] in g.relevant_ids]
        again = not g.enough and g.better_query and g.better_query not in s["tried"] and len(s["tried"]) < MAX_SEARCHES
        note = "Found what's needed" if g.enough else "Not enough yet, trying another search" if again else "Your documents don't fully answer this"
        return Command(goto="retrieve" if again else "draft",
                       update={"passages": keep, "steps": s["steps"] + [note], **({"query": g.better_query} if again else {})})

    def draft(s: State):
        text = brain(s["user_id"]).draft(s["email"], s["passages"], s["style"], s["draft"], s["feedback"])
        return {"draft": text, "steps": s["steps"] + ["Rewrote the draft" if s["draft"] else "Wrote a draft"]}

    def check(s: State) -> Command:
        c = brain(s["user_id"]).check(s["email"], s["passages"], s["draft"])
        # One automatic repair, only when there are facts to repair it with.
        fix = c.concerns and s["passages"] and s["redrafts"] < MAX_REDRAFTS
        note = f"Fact check: {len(c.concerns)} {'point' if len(c.concerns) == 1 else 'points'} to look at" if c.concerns else "Fact check passed"
        return Command(goto="draft" if fix else "review", update={
            "concerns": c.concerns, "steps": s["steps"] + [note],
            **({"redrafts": s["redrafts"] + 1, "feedback": "\n".join(c.concerns)} if fix else {})})

    def review(s: State) -> Command:
        # The graph stops here and is saved. It continues when the user decides, even days later.
        decision = interrupt({"draft": s["draft"]})
        if decision["action"] == "approve":
            return Command(goto="send", update={"draft": decision["body"]})
        if decision["action"] == "revise":
            return Command(goto="draft", update={"draft": decision["body"], "feedback": decision["feedback"],
                                                 "redrafts": MAX_REDRAFTS, "steps": s["steps"] + ["You asked for a change"]})
        return Command(goto=END, update={"outcome": "discarded"})

    def send_node(s: State) -> Command:
        error = send(s["email_id"], s["draft"])
        if error:
            return Command(goto="review", update={"send_error": error})
        return Command(goto=END, update={"outcome": "sent", "send_error": "", "steps": s["steps"] + ["You approved it and it was sent"]})

    g = StateGraph(State)
    g.add_node("triage", triage)
    g.add_node("retrieve", retrieve)
    g.add_node("grade", grade, destinations=("retrieve", "draft"))
    g.add_node("draft", draft)
    g.add_node("check", check, destinations=("draft", "review"))
    g.add_node("review", review, destinations=("send", "draft", END))
    g.add_node("send", send_node, destinations=("review", END))
    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", lambda s: "retrieve" if s["needs_reply"] else END, ["retrieve", END])
    g.add_edge("retrieve", "grade")
    g.add_edge("draft", "check")
    return g.compile(checkpointer=checkpointer)
