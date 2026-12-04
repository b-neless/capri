from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from capri.core.permissions.policy import Risk
from capri.core.tools.base import ToolContext, ToolInput, ToolSpec
from capri.core.tools.builtin.deps import ToolDeps

Category = Literal["semantic", "episodic", "procedural", "preference", "project"]


class RememberIn(ToolInput):
    content: str = Field(min_length=1, max_length=2000, description="The fact, preference or procedure to keep.")
    category: Category | None = Field(None, description="Leave empty to infer.")
    importance: float = Field(0.5, ge=0, le=1)
    project: str = Field("", max_length=120)


class SearchIn(ToolInput):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(5, ge=1, le=20)


class UpdateIn(ToolInput):
    memory_id: int
    content: str = Field(min_length=1, max_length=2000)


class ForgetIn(ToolInput):
    memory_ids: list[int] = Field(min_length=1, max_length=50)


class RecentIn(ToolInput):
    limit: int = Field(10, ge=1, le=50)


def memory_tools(deps: ToolDeps) -> list[ToolSpec]:
    svc = deps.memory

    def remember(args: RememberIn, _ctx: ToolContext) -> dict[str, Any]:
        memory = svc.remember(args.content, category=args.category, importance=args.importance,
                              project=args.project, source="assistant")
        return {"id": memory.id, "content": memory.content, "category": memory.category}

    def search(args: SearchIn, _ctx: ToolContext) -> dict[str, Any]:
        hits = svc.search(args.query, limit=args.limit)
        return {"memories": [{"id": h.memory.id, "content": h.memory.content, "category": h.memory.category,
                              "updated": h.memory.updated_at.date().isoformat()} for h in hits]}

    def recent(args: RecentIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"memories": [{"id": m.id, "content": m.content, "category": m.category}
                             for m in svc.list_memories(limit=args.limit)]}

    def update(args: UpdateIn, _ctx: ToolContext) -> dict[str, Any]:
        memory = svc.supersede(args.memory_id, args.content)
        return {"id": memory.id, "content": memory.content, "replaced": args.memory_id}

    def forget(args: ForgetIn, _ctx: ToolContext) -> dict[str, Any]:
        return {"deleted": svc.forget(args.memory_ids)}

    def describe_forget(args: ForgetIn) -> str:
        previews = []
        for memory_id in args.memory_ids[:5]:
            try:
                previews.append(f"“{svc.get(memory_id).content[:80]}”")
            except Exception:
                previews.append(f"#{memory_id}")
        more = f" and {len(args.memory_ids) - 5} more" if len(args.memory_ids) > 5 else ""
        return "Permanently forget " + ", ".join(previews) + more

    return [
        ToolSpec("memory_remember", "Store a durable fact, preference, procedure or project note about the user. "
                 "Never store passwords, keys or card numbers.", RememberIn, remember, Risk.LOW,
                 side_effects="stores a memory", idempotent=True,
                 summarize=lambda a: f"Remember “{a.content[:80]}”"),
        ToolSpec("memory_search", "Search long-term memory.", SearchIn, search, Risk.READ_ONLY, idempotent=True),
        ToolSpec("memory_recent", "List the most recently stored memories.", RecentIn, recent, Risk.READ_ONLY,
                 idempotent=True),
        ToolSpec("memory_update", "Correct a stored memory (the old version is kept as superseded).", UpdateIn,
                 update, Risk.LOW, side_effects="replaces a memory", idempotent=True,
                 summarize=lambda a: f"Update memory #{a.memory_id} to “{a.content[:80]}”"),
        ToolSpec("memory_forget", "Permanently delete memories by id. Needs user approval.", ForgetIn, forget,
                 Risk.HIGH, side_effects="permanently deletes memories", idempotent=True,
                 summarize=describe_forget),
    ]
