"""Interface-independent assistant service: the agent, plus the lexical baseline for comparison."""

import os
from collections.abc import Sequence
from typing import Literal
from pathlib import Path
from textwrap import shorten

from company_assistant.actions import ACTIONS_PATH, ActionStore
from company_assistant.agent import answer_with_agent
from company_assistant.connectors import load_all_documents, load_live_github
from company_assistant.models import Answer, Citation, EmployeeContext
from company_assistant.index import SemanticIndex
from company_assistant.llm import create_chat_model
from company_assistant.retrieval import lexical_search


def _excerpt(content: str, width: int = 240) -> str:
    """Create a compact readable preview without cutting a word in half."""

    normalized = " ".join(content.split())
    return shorten(normalized, width=width, placeholder="...")


def answer_with_baseline(
    question: str,
    employee: EmployeeContext,
    data_root: Path = Path("data/raw"),
    live_repository: str | None = None,
) -> Answer:
    """Return extractive evidence from the deterministic starter retriever.

    Participants replace or extend this baseline with semantic retrieval and a
    tool-using agent. Keeping it runnable provides a comparison point.
    """

    live_documents, live_note = load_live_github(live_repository)
    documents = [*load_all_documents(data_root), *live_documents]
    results = lexical_search(question, documents, employee)
    if not results:
        return Answer(
            status="insufficient_evidence",
            text="I could not find permitted evidence for this question.",
            trace=["Loaded local exports", live_note, "Applied role filter", "Ran lexical search"],
        )

    evidence_lines = [
        f"- {result.document.title}: {_excerpt(result.document.content)}"
        for result in results
    ]
    citations = [
        Citation(
            source_id=result.document.source_id,
            title=result.document.title,
            source_type=result.document.source_type,
            source_path=result.document.source_path,
            occurred_at=result.document.occurred_at,
        )
        for result in results
    ]
    return Answer(
        status="evidence_found",
        text="Baseline evidence found:\n" + "\n".join(evidence_lines),
        citations=citations,
        trace=[
            "Loaded local exports",
            live_note,
            f"Applied role filter for {employee.role}",
            f"Returned {len(results)} lexical results",
            "No language model or agent was used",
        ],
    )


def state_dir() -> Path:
    """Where the index, approval audit log and feedback persist (a volume in Docker)."""
    return Path(os.getenv("ASSISTANT_STATE_DIR", "data"))


class AssistantService:
    """The evaluated agent, shared by Streamlit and FastAPI; the baseline stays for comparison."""

    def __init__(
        self,
        index_path: Path,
        actions_path: Path = ACTIONS_PATH,
        data_root: Path = Path("data/raw"),
        live_repository: str | None = None,
    ) -> None:
        # shortcut: one Qdrant folder per process (local mode locks it); use a server for shared use.
        self.index = SemanticIndex(index_path)
        self.actions = ActionStore(actions_path)
        self.data_root = data_root
        self.live_repository = live_repository

    def ask(
        self,
        question: str,
        employee: EmployeeContext,
        history: Sequence[dict[str, str]] = (),
        mode: Literal["hybrid", "semantic", "lexical"] = "hybrid",
        provider: str | None = None,
        model_name: str | None = None,
    ) -> Answer:
        """Answer with the agent (hybrid or semantic retrieval), or the lexical baseline (no model).

        provider and model_name pick where the agent model runs (e.g. groq or ollama); None uses .env.
        """
        if mode == "lexical":
            answer = answer_with_baseline(question, employee, self.data_root, self.live_repository)
            answer.trace.insert(0, "Lexical baseline selected: word overlap only, no language model")
            return answer
        live_documents, live_note = load_live_github(self.live_repository)
        local_documents = load_all_documents(self.data_root)
        if not live_documents:  # freshness: say how old the local export is
            exported = max(
                (d.occurred_at for d in local_documents if d.source_type == "github" and d.occurred_at),
                default=None,
            )
            if exported:
                live_note += f"; local GitHub export is from {exported.date().isoformat()}"
        documents = [*local_documents, *live_documents]
        sync = self.index.sync(documents)
        sync_note = f"Index synced at {sync['last_indexed']}: " + ", ".join(
            f"{key} {value}" for key, value in sync.items() if key != "last_indexed"
        )
        try:
            chat = create_chat_model(provider=provider, model_name=model_name) if provider or model_name else None
            answer = answer_with_agent(
                question, employee, documents, self.index, history=history, actions=self.actions,
                mode=mode, model=chat,
            )
        except Exception as error:  # e.g. no model key configured: degrade to the baseline
            answer = answer_with_baseline(question, employee, self.data_root, self.live_repository)
            answer.trace.insert(0, f"Agent unavailable ({type(error).__name__}); lexical baseline shown")
        answer.trace[:0] = [live_note, sync_note]
        return answer
