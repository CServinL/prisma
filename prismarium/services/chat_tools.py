"""Chat tool registry — pattern-based, not native function-calling.

ADR-014's appendix documents why: an empirical comparison on the actual
local chat model (qwen2.5:7b) showed native Ollama tool-calling picking the
wrong tool and over-triggering, while a hand-written text-pattern
convention was reliably correct. Each tool is invoked by the model writing
a line like `SEARCH_VAULT: <query>`; ChatAgent's loop detects that pattern,
calls the matching function here, and feeds the (sanitized) result back.

Only search_vault and graph_context are implemented for this first
increment — TODO.md's design also sketches expand_node, get_full_text,
god_nodes, surprising_connections, suggest_questions; only get_full_text's
consultation-sub-agent redesign remains deferred, the rest are built.
"""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import numpy as np
from pydantic import BaseModel

from prismarium.agents.session_graph import build_session_graph
from prismarium.services.chroma_service import ChromaIndexer
from prismarium.services.injection_defense import wrap_untrusted
from prismarium.services.knowledge_graph_client import KnowledgeGraphClient
from prismarium.services.vault import VaultService
from prismarium.storage.models.vault_models import Chat

if TYPE_CHECKING:
    import networkx as nx
    from prismarium.integrations.zotero.client import ZoteroClient

_log = logging.getLogger("prismarium.chat_tools")

_EXCERPT_CHARS = 800


class ToolResult(BaseModel):
    # `text` is what goes back into the model's context (already sanitized/
    # wrapped as untrusted content). `raw` is the structured data the UI can
    # render directly (source files, scores) without re-parsing prose.
    text: str
    raw: list[dict] = []


class ToolSpec(BaseModel):
    name: str
    marker: str
    description: str
    # `ChatToolbox` method name this marker dispatches to — resolved via
    # getattr in `call()`, so a new tool is one TOOLS entry + one method,
    # not also an edit to a hardcoded if/elif chain.
    handler: str
    # True for tools that return citable content (a `Sources:` header or a
    # real slug wrapper), empty text when they have nothing. `chat_agent.py`'s
    # `_GROUNDING_TOOLS` is derived from this flag.
    grounding: bool = False
    hidden_when_native_reasoning: bool = False
    # ZOTERO_SEARCH only makes sense when a Zotero library is actually
    # configured and reachable (online mode) -- see system_prompt_tool_
    # section()'s zotero_available param and app.py's two ChatToolbox
    # construction sites, which decide this per request/reload from
    # _zotero.is_available().
    hidden_when_zotero_unavailable: bool = False


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="search_vault",
        marker="SEARCH_VAULT",
        handler="_search_vault",
        grounding=True,
        description=(
            "Semantic search over the vault's ChromaDB embedding index — finds "
            "notes/sources/chats by meaning, not just keyword match. Default "
            "first step for almost any question about the user's notes/papers."
        ),
    ),
    ToolSpec(
        name="graph_context",
        marker="GRAPH_CONTEXT",
        handler="_graph_context",
        grounding=True,
        description=(
            "Traverses the Knowledge Graph (KG) — entities and relationships "
            "extracted across the whole vault — to answer questions about how "
            "things connect. Call when the question is about how things relate "
            "to each other, or a vault search alone would likely be "
            "scattered/incomplete."
        ),
    ),
    ToolSpec(
        name="expand_node",
        marker="EXPAND_NODE",
        handler="_expand_node",
        grounding=True,
        description=(
            "Given one knowledge-graph entity id (as shown in a GRAPH_CONTEXT "
            "or GOD_NODES result), returns its direct one-hop neighbours and "
            "the relationships to them. Call to follow a specific thread after "
            "a broader tool named an entity worth drilling into. "
            "Format: EXPAND_NODE: <entity_id>"
        ),
    ),
    ToolSpec(
        name="god_nodes",
        marker="GOD_NODES",
        handler="_god_nodes",
        grounding=True,
        description=(
            "Lists the most-connected hub entities across the whole vault — "
            "the things everything else relates to. Call for broad/orienting "
            "questions with no specific narrow target (\"what are the big "
            "themes in my notes about X\"), or to orient before diving into "
            "specifics. The query text is ignored; write GOD_NODES: -"
        ),
    ),
    ToolSpec(
        name="surprising_connections",
        marker="SURPRISING_CONNECTIONS",
        handler="_surprising_connections",
        grounding=True,
        description=(
            "Lists 2-hop links between entities that no single document ever "
            "stated directly — connections that only emerge from the graph "
            "itself. Call when the user explicitly asks for unexpected/"
            "creative connections, or when direct search results seem too "
            "narrow/obvious for what's being asked. The query text is "
            "ignored; write SURPRISING_CONNECTIONS: -"
        ),
    ),
    ToolSpec(
        name="suggest_questions",
        marker="SUGGEST_QUESTIONS",
        handler="_suggest_questions",
        grounding=True,
        description=(
            "Proposes grounded follow-up questions, each tied to one vault "
            "document. Call at the end of an answer, or when the user seems "
            "stuck / asks what to explore next. The query text is ignored; "
            "write SUGGEST_QUESTIONS: -"
        ),
    ),
    ToolSpec(
        name="read_source",
        marker="READ_SOURCE",
        handler="_read_source",
        grounding=True,
        description=(
            "Reads a bounded leading excerpt of one specific vault document, "
            "addressed by its exact slug. Last resort — only when a specific "
            "document is clearly central and SEARCH_VAULT/GRAPH_CONTEXT "
            "haven't given enough of its actual text. Never call by default. "
            "Format: READ_SOURCE: <slug>"
        ),
    ),
    ToolSpec(
        name="recall",
        marker="RECALL",
        handler="_recall",
        description=(
            "Searches THIS conversation's own history — earlier turns, tool "
            "results, and claims — for something you saw before but that "
            "isn't shown above (older turns roll off as the conversation "
            "grows). Call when you need to remember something specific from "
            "earlier in this same chat, not for new information from the vault."
        ),
    ),
    ToolSpec(
        name="think",
        marker="THINK",
        handler="_think",
        description=(
            "Externalizes one reasoning step before you answer — write down "
            "what you're weighing, checking, or ruling out. Call it as many "
            "times in a row as you need while working through a multi-step "
            "question, then answer normally once you've reasoned it through. "
            "Not for looking anything up — SEARCH_VAULT/GRAPH_CONTEXT/RECALL "
            "do that."
        ),
        hidden_when_native_reasoning=True,
    ),
    ToolSpec(
        name="zotero_search",
        marker="ZOTERO_SEARCH",
        handler="_zotero_search",
        grounding=True,
        description=(
            "Searches the user's whole Zotero library (title/author/text, via "
            "Zotero's own search) — including items never imported into the "
            "vault. SEARCH_VAULT only covers what's already been deliberately "
            "imported (see docs/dev/architecture.md on the Zotero/vault "
            "boundary); call this too when SEARCH_VAULT comes back empty and "
            "the question is the kind a saved paper might answer — a bookmarked "
            "abstract can be useful even before anyone imports the full item."
        ),
        hidden_when_zotero_unavailable=True,
    ),
]

TOOL_CALL_RE = re.compile(
    r"^(" + "|".join(re.escape(t.marker) for t in TOOLS) + r"):\s*(.+)$",
    re.MULTILINE,
)

_SPEC_BY_MARKER: dict[str, ToolSpec] = {t.marker: t for t in TOOLS}

# ADR-017 claim attribution. Same pattern-based convention as tool calls
# (ADR-014's appendix found free-text markers more reliable than native
# function-calling on today's local model) -- a single trailing line rather
# than a new per-line marker, since footnote data is naturally a list, not
# a single value. Only the *last* match is used (ChatAgent.respond) in case
# the model discusses the format itself earlier in its answer.
FOOTNOTES_LINE_RE = re.compile(r"^FOOTNOTES_JSON:\s*(.+)$", re.MULTILINE)

# The producer (system_prompt_footnote_section, below) and the parser
# (chat_agent.py's _RawWarrant.backing) must agree on this -- a self-report
# with a real, otherwise-valid warrant.backing longer than this is dropped
# entirely by the parser's hard max_length, so the model needs to know the
# ceiling exists, not just discover it by having a whole claim silently
# vanish once it names one too many real slugs.
MAX_WARRANT_BACKING = 20


def system_prompt_tool_section(has_native_reasoning: bool = True, zotero_available: bool = False) -> str:
    visible = [
        t for t in TOOLS
        if not (t.hidden_when_native_reasoning and has_native_reasoning)
        and not (t.hidden_when_zotero_unavailable and not zotero_available)
    ]
    lines = [
        "You have tools you may call by writing a line in exactly this "
        "format, and nothing else on that line:",
    ]
    for t in visible:
        lines.append(f"{t.marker}: <query text>")
    lines.append("")
    for t in visible:
        lines.append(f"- {t.marker} — {t.description}")
    give_up_line = (
        "If SEARCH_VAULT (and GRAPH_CONTEXT, if relevant) come back empty "
        "or irrelevant, "
        + ("call ZOTERO_SEARCH before giving up -- only once that also "
           "comes back empty or irrelevant should you " if zotero_available
           else "")
        + "say so plainly and stop there -- do not fall back to answering "
        "from your own general knowledge."
    )
    lines.append(
        "\nFor any question with actual factual content -- even one that "
        "sounds like general knowledge -- call SEARCH_VAULT first, before "
        "answering from your own training knowledge. The user's vault may "
        "have relevant notes you have no way of knowing about otherwise. "
        "Only skip straight to answering, with no tool line, for messages "
        "with no factual content to check at all: greetings, thanks, or a "
        f"question about this conversation itself. {give_up_line} "
        "Only answer from your own knowledge when "
        "the user has explicitly asked for your opinion, take, or analysis "
        "(e.g. \"what do you think\", \"in your opinion\") -- and even "
        "then, mark that content ai-inference below, every time, with no "
        "exceptions."
    )
    return "\n".join(lines)


def system_prompt_footnote_section() -> str:
    """ADR-017: mark, per claim, whether it's traceable to a specific vault
    document or is the model's own inference -- mirroring academic citation
    practice. See docs/dev/concepts/claim.md for the full field reference;
    this is the operational instruction, not the design rationale."""
    return "\n".join([
        "For every substantive claim in your answer (not filler like "
        '"Sure, here\'s what I found"), mark where it came from, so the '
        "reader can tell what traces to a document vs. what is your own "
        "reasoning. An unmarked substantive claim is treated exactly as "
        "badly as a factual error -- there is no acceptable middle ground "
        "where content just doesn't have a type:",
        "",
        "- Right after a claim that traces to a document, write an inline "
        "marker in this exact format: [^N] where N is the next unused "
        "number, starting at 1 (e.g. \"...uses self-attention[^1].\"). Do "
        "this whether it's a direct quote, a paraphrase of one document, "
        "or a claim that connects/synthesizes two or more documents.",
        "- Right after a claim that is your own reasoning, generalization, "
        "or general knowledge -- NOT traceable to any specific document "
        "you were given -- also mark it with the next [^N], but it will "
        "get relation \"ai-inference\" below. You do not need to mark "
        "filler or purely conversational sentences, only actual claims.",
        "- Place each [^N] immediately next to the exact sentence or span "
        "it supports, at the point in your answer where you make that "
        "claim -- NOT gathered together at the end. A citation marker is "
        "tied to precisely that text, so \"...uses self-attention[^1], "
        "and normalizes with RMSNorm[^2].\" is correct; writing the full "
        "sentence with no markers and then appending \"[^1][^2]\" "
        "afterward is wrong, even though it looks similar. If your "
        "answer makes three separate claims, it should have three "
        "markers at three different places in the text, not clustered "
        "in one spot.",
        "- Only cite documents you actually saw in a tool result in this "
        "conversation (their exact slug, shown as the `path=` of an "
        "<untrusted_source> block, or in a GRAPH_CONTEXT tool result's "
        "\"Sources:\" line). Never invent a slug.",
        "",
        "After your answer, on its own final line, list every [^N] marker "
        "you used as a single-line JSON array, exactly in this format:",
        "",
        'FOOTNOTES_JSON: [{"index": 1, "relation": "citation", '
        '"sources": ["slug-a"]}, {"index": 2, "relation": "paraphrase", '
        '"sources": ["slug-a"]}, {"index": 3, "relation": "relational", '
        '"sources": ["slug-b", "slug-c"]}, {"index": 4, '
        '"relation": "ai-inference", "sources": []}]',
        "",
        "relation is one of:",
        "- citation — an exact/verbatim quote, exactly one source",
        "- paraphrase — a close restatement in your own words of one "
        "source's content, exactly one source",
        "- attribution — paraphrased/synthesized from one source, exactly "
        "one source",
        "- relational — connects or synthesizes across sources, two or "
        "more sources (this is what a GRAPH_CONTEXT result usually is)",
        "- ai-inference — your own reasoning, no document behind it, "
        "sources must be an empty list",
        "",
        "You may optionally add any of these three keys to an entry -- omit "
        "any you have nothing to say for, they are never required:",
        '- "qualifier" — one of "certain" / "probable" / "possible" / '
        '"tentative" (use "tentative" for a hypothesis you are not '
        "asserting as established) -- the claim's epistemic strength.",
        '- "warrant": {"text": "...", "backing": ["slug", ...]} -- the '
        "reasoning bridge explaining *why* the evidence supports this "
        "specific claim, when that's not obvious from the claim alone. "
        "For a sourced claim (citation/paraphrase/attribution/relational), "
        "that's why the sources support it. For ai-inference (no sources), "
        "it's your own reasoning process itself -- leave backing empty in "
        "that case, since there's nothing to cite. backing otherwise "
        "follows the same rule as sources: only real slugs you actually "
        f"saw, never invented, and at most {MAX_WARRANT_BACKING} of them "
        "-- past that the whole claim is dropped, not just the extra ones.",
        '- "rebuts": N -- the index of another [^N] footnote IN THIS SAME '
        "ANSWER that this claim contradicts or states an exception/"
        "limitation to (e.g. a caveat on an earlier claim). Only ever "
        "points at a footnote from this answer, never an earlier turn.",
        "",
        'e.g. {"index": 2, "relation": "paraphrase", "sources": ["slug-a"], '
        '"qualifier": "probable", "rebuts": 1}',
        "",
        "If you added no [^N] markers at all, still write "
        '"FOOTNOTES_JSON: []" as the last line -- do not omit it.',
    ])


class ChatToolbox:
    """Dispatches a detected tool marker to its implementation. Holds the
    already-constructed service instances (same ones app.py's other
    endpoints use) rather than constructing its own."""

    def __init__(
        self, chroma: ChromaIndexer, kg: KnowledgeGraphClient, vault: VaultService,
        zotero: "ZoteroClient | None" = None,
    ) -> None:
        self._chroma = chroma
        self._kg = kg
        self._vault = vault
        # None when Zotero isn't configured/reachable (offline mode, or no
        # library set up at all) -- app.py only advertises ZOTERO_SEARCH to
        # the model (system_prompt_tool_section's zotero_available) when
        # this is set, so _zotero_search below should never actually be
        # reached while it's None, but stays defensive rather than assuming.
        self._zotero = zotero

    @property
    def zotero_available(self) -> bool:
        """Whether ZOTERO_SEARCH should be advertised to the model at all --
        system_prompt_tool_section()'s zotero_available param reads this
        (via ChatAgent, see its __init__) rather than callers having to keep
        a second, separately-passed bool in sync with whatever `zotero`
        this toolbox was actually constructed with."""
        return self._zotero is not None

    def call(
        self, marker: str, query: str, *,
        session_graph: "nx.MultiDiGraph | None" = None, remaining_budget: int = 4000,
        chat_slug: str | None = None,
    ) -> ToolResult:
        spec = _SPEC_BY_MARKER.get(marker)
        if spec is None:
            raise ValueError(f"unknown tool marker: {marker!r}")
        if spec.handler == "_recall":
            # The only handler needing session context, not just the query
            # text -- kept as a narrow special case rather than widening
            # every handler's signature.
            return self._recall(query, session_graph, remaining_budget, chat_slug)
        return getattr(self, spec.handler)(query)

    def _think(self, query: str) -> ToolResult:
        # No external lookup, unlike the other tools -- THINK is a
        # self-reflection scratchpad, so the loop just needs a minimal
        # acknowledgment to continue on, not real "tool" output.
        return ToolResult(
            text="(thought recorded — continue reasoning, or give your final answer if you're ready)",
            raw=[],
        )

    def get_node_text(self, slug: str) -> str | None:
        """Resolves a footnote's `sources` slug back to plain text, for
        ADR-017's faithfulness_checked verification (ChatAgent._verify_footnote).
        Covers the same node types footnotes/wiki-links can point to --
        Note/Source's `body`, or a Chat's full message transcript joined, plus
        `zotero:<item_key>` (see _zotero_search) since a Zotero bookmark has
        no vault slug to resolve any other way. Returns None on a missing/
        unresolvable slug rather than raising, so one stale or hallucinated
        slug doesn't break verification for the other footnotes in the same
        turn."""
        if slug.startswith("zotero:"):
            if self._zotero is None:
                return None
            item = self._zotero.get_item(slug.removeprefix("zotero:"))
            return item.abstract_note if item else None
        try:
            node = self._vault.get_any(slug)
        except FileNotFoundError:
            return None
        if isinstance(node, Chat):
            return "\n\n".join(m.content.value for m in node.messages) or None
        return getattr(node, "body", None) or None

    def slug_resolves(self, slug: str) -> bool:
        """ADR-020: hard-validates a claim's `sources` entries against real
        vault nodes -- existence only, unlike get_node_text() above, which
        also treats an empty-body node as unresolved (wrong check here: a
        real but currently-empty Note is still a real slug, just not
        useful as faithfulness-check input). A `zotero:<item_key>` entry
        (see _zotero_search) resolves against the Zotero library instead --
        it was never going to be a vault slug in the first place."""
        if slug.startswith("zotero:"):
            if self._zotero is None:
                return False
            return self._zotero.get_item(slug.removeprefix("zotero:")) is not None
        try:
            self._vault.get_any(slug)
            return True
        except FileNotFoundError:
            return False

    def _search_vault(self, query: str, top_k: int = 5) -> ToolResult:
        if self._chroma.embedding_model_mismatch:
            # Distinct from an empty `hits` list -- that means "searched
            # and found nothing," this means "couldn't search at all," and
            # the model needs to say which one happened, not paper over it.
            return ToolResult(
                text="(vector search is currently unavailable -- the embedding model "
                     "configured for retrieval doesn't match the one that built the vault "
                     "index; tell the user this needs attention, don't guess at an answer "
                     "instead)",
                raw=[],
            )
        hits = self._chroma.query(query, top_k=top_k)
        items = []
        for h in hits:
            path = self._vault.root / h.source_file
            try:
                # bounded read -- an excerpt shouldn't pull a large vault
                # document fully into memory first (matches source_reader).
                with path.open("r", encoding="utf-8", errors="replace") as f:
                    excerpt = f.read(_EXCERPT_CHARS)
            except OSError:
                excerpt = ""
            items.append({"source_file": h.source_file, "score": h.score, "text": excerpt})
        # Wrapped under the vault slug (not the raw source_file path) --
        # this is exactly the identifier a footnote's `sources` list
        # expects (ADR-017), so the model can copy it verbatim. Compound
        # `dir--name` slug, not the bare stem: two same-named files in
        # different folders must not collapse to one citation.
        wrapped = "\n\n".join(
            wrap_untrusted(self._vault.slug_for_relpath(i["source_file"]), i["text"])
            for i in items if i["text"]
        )
        return ToolResult(text=wrapped, raw=items)

    def _zotero_search(self, query: str, limit: int = 5) -> ToolResult:
        """Reaches into the whole Zotero library -- including bookmarks never
        deliberately imported into the vault (see CLAUDE.md's "Zotero is the
        bookmark layer... vault is the second brain" boundary), so a paper
        the user saved but hasn't brought into the vault yet is still
        findable here even though SEARCH_VAULT would never see it.
        `self._zotero` is None whenever this shouldn't have been reachable
        at all (see __init__) -- defensive, not the expected path, since
        app.py only advertises ZOTERO_SEARCH when a client is configured."""
        if self._zotero is None:
            return ToolResult(
                text="(Zotero is not configured/reachable right now -- tell the user this "
                     "needs attention, don't guess at an answer instead)",
                raw=[],
            )
        try:
            items = self._zotero.search_items(query, limit=limit)
        except Exception as exc:
            _log.warning("zotero_search failed: %s", exc)
            return ToolResult(text="(Zotero search failed -- try again, or search the vault instead)", raw=[])
        parts, raw = [], []
        for item in items:
            if not item.abstract_note:
                continue
            authors = ", ".join(item.authors) or "unknown author"
            header = f"{item.title or '(untitled)'} -- {authors}"
            if item.year:
                header += f" ({item.year})"
            parts.append(wrap_untrusted(f"zotero:{item.key}", f"{header}\n\n{item.abstract_note}"))
            raw.append({"key": item.key, "title": item.title, "year": item.year})
        return ToolResult(text="\n\n".join(parts), raw=raw)

    def _graph_context(self, query: str, budget: int = 1500) -> ToolResult:
        results = self._kg.query(query, budget=budget)
        text = results[0].text if results else ""
        sources = results[0].sources if results else []
        if text:
            # `relational` footnotes need 2+ sources (see FootnoteRelation
            # docs) -- listing them explicitly, not just relying on the
            # slugs already mentioned in `text`'s prose lines, gives the
            # model an unambiguous list to copy into FOOTNOTES_JSON.
            header = f"Sources: {', '.join(sources)}\n\n" if sources else ""
            wrapped = wrap_untrusted("knowledge-graph", header + text)
        else:
            wrapped = ""
        return ToolResult(text=wrapped, raw=[r.model_dump() for r in results])

    def _expand_node(self, query: str) -> ToolResult:
        """One-hop graph traversal from an entity id — neighbours, the edges
        to them (direction preserved), and a `Sources:` header of the
        documents behind them. Empty text when nothing is citable."""
        node_id = query.strip()
        resp = self._kg.expand_node(node_id)
        if not resp.entities:
            return ToolResult(text="", raw=[])
        raw = [resp.model_dump()]
        # Only render edges that carry their own source_file -- an uncitable
        # edge shown under another edge's `Sources:` header would let the
        # model attribute it to the wrong document. Cite the edge's
        # source_file, not the neighbour entity's (last-writer).
        labels = {e.id: e.label for e in resp.entities}
        lines = []
        slugs: list[str] = []
        for edge in resp.edges:
            if not edge.source_file:
                continue
            slug = self._vault.slug_for_relpath(edge.source_file)
            if slug not in slugs:
                slugs.append(slug)
            other_id = edge.target if edge.source == node_id else edge.source
            other = f"{labels.get(other_id, other_id)} ({other_id})"
            lines.append(
                f"{node_id} --[{edge.relation}]--> {other}" if edge.source == node_id
                else f"{other} --[{edge.relation}]--> {node_id}"
            )
        if not lines:
            return ToolResult(text="", raw=raw)
        wrapped = wrap_untrusted(
            "knowledge-graph", f"Sources: {', '.join(slugs)}\n\n" + "\n".join(lines)
        )
        return ToolResult(text=wrapped, raw=raw)

    def _god_nodes(self, query: str) -> ToolResult:
        """Highly-connected hub entities across the whole vault. The query
        text is ignored (there's nothing to filter by) — this is an
        orienting primitive."""
        entities = self._kg.god_nodes(limit=15)
        raw = [e.model_dump() for e in entities]
        # Only hubs whose edges have resolvable provenance -- a line with no
        # citable source under a shared header misattributes it.
        citable = [e for e in entities if e.source_files]
        if not citable:
            return ToolResult(text="", raw=raw)
        slugs = list(dict.fromkeys(
            self._vault.slug_for_relpath(s) for e in citable for s in e.source_files
        ))
        lines = [
            f"- {e.label} ({e.degree} connections)"
            + (f" — e.g. {', '.join(e.sample_relations)}" if e.sample_relations else "")
            for e in citable
        ]
        wrapped = wrap_untrusted(
            "knowledge-graph", f"Sources: {', '.join(slugs)}\n\n" + "\n".join(lines)
        )
        return ToolResult(text=wrapped, raw=raw)

    def _surprising_connections(self, query: str) -> ToolResult:
        """Links between entities that no single document asserted directly
        — cached (see KnowledgeGraphService.surprising_connections()). Query
        text ignored, same as GOD_NODES. `--` not `-->`: the scan doesn't
        keep which side stored each hop's relation. The `Sources:` header is
        the two documents behind the link's hops."""
        links = self._kg.surprising_connections(limit=15)
        raw = [c.model_dump() for c in links]
        # A link is a claim between its two endpoint documents -- render only
        # links where both are resolvable.
        citable = [c for c in links if c.source_file_a and c.source_file_b]
        if not citable:
            return ToolResult(text="", raw=raw)
        lines = [
            f"- {c.entity_a} --[{c.relation_a}]-- {c.bridge} --[{c.relation_b}]-- {c.entity_b}"
            for c in citable
        ]
        slugs = list(dict.fromkeys(
            self._vault.slug_for_relpath(s) for c in citable
            for s in (c.source_file_a, c.source_file_b)
        ))
        wrapped = wrap_untrusted(
            "knowledge-graph", f"Sources: {', '.join(slugs)}\n\n" + "\n".join(lines)
        )
        return ToolResult(text=wrapped, raw=raw)

    def _suggest_questions(self, query: str) -> ToolResult:
        """Grounded follow-up questions, each tied to one document -- cached
        (see KnowledgeGraphService.suggest_questions()). Query text ignored,
        same as GOD_NODES/SURPRISING_CONNECTIONS."""
        questions = self._kg.suggest_questions(limit=15)
        raw = [q.model_dump() for q in questions]
        # Defensive, same as _god_nodes/_surprising_connections above, even
        # though every row is constructed with a source_file by design --
        # citability must never be assumed from shape alone.
        citable = [q for q in questions if q.grounding_source_file]
        if not citable:
            return ToolResult(text="", raw=raw)
        slugs = list(dict.fromkeys(
            self._vault.slug_for_relpath(q.grounding_source_file) for q in citable
        ))
        lines = [f"- {q.question}" for q in citable]
        wrapped = wrap_untrusted(
            "knowledge-graph", f"Sources: {', '.join(slugs)}\n\n" + "\n".join(lines)
        )
        return ToolResult(text=wrapped, raw=raw)

    def _read_source(self, query: str) -> ToolResult:
        """Bounded leading excerpt of one vault document, addressed by slug.
        The chat tool only exposes summary mode — section/literal are for
        the REST surface (GET /notes/{slug}/read)."""
        from prismarium.services.source_reader import read_source
        slug = query.strip()
        try:
            resp = read_source(self._vault, slug, mode="summary")
        except FileNotFoundError:
            return ToolResult(text="", raw=[])
        wrapped = wrap_untrusted(slug, resp.text) if resp.text else ""
        return ToolResult(text=wrapped, raw=[resp.model_dump()])

    # ── RECALL (ADR-019, docs/dev/specs/chat-session-graph.md) ───────────────

    def _recall(
        self, query: str, session_graph: "nx.MultiDiGraph | None", remaining_budget: int,
        chat_slug: str | None = None,
    ) -> ToolResult:
        """Searches the whole session graph (not just tool-call/thinking
        branches -- `_bounded_history()`/`SessionOrchestrator.bounded_history()`
        already drop whole rolled-off turns, which `RECALL` must be able to
        reach too), ranked by embedding similarity to `query` when the
        embedding lease is granted, degrading to recency order otherwise --
        never silently returning nothing just because the shared local
        compute is busy.

        `chat_slug` (the active chat's own slug) additionally pulls in the
        `_RECALL_CROSS_CHAT_LIMIT` most-recently-modified *other* chats'
        graphs -- cservinl's reasoning: recalling every chat in the vault
        gets more expensive (a full graph rebuild + embed pass per chat)
        with no bound as the vault grows, and the most recently active other
        chats are the ones most likely to actually be relevant to what's
        being discussed right now, so that's the cheap, well-justified place
        to cut rather than an arbitrary cap. Cross-chat candidates are
        scored with `_RECALL_CROSS_CHAT_DISCOUNT` applied -- "a lower grade
        of attention" -- so an in-chat match wins unless a cross-chat one is
        substantially more relevant. None if `chat_slug` isn't given (tests,
        or any caller that doesn't have an active chat to exclude), matching
        the original single-chat-only behavior exactly."""
        candidates: list[tuple[str, str, str, str | None]] = []
        if session_graph is not None:
            candidates += [
                (node_id, attrs["kind"], text, None)
                for node_id, attrs in session_graph.nodes(data=True)
                if (text := _recall_node_text(attrs["kind"], attrs["data"]))
            ]
        cross_chat: list[tuple[str, str, str, str | None]] = []
        if chat_slug is not None:
            for other in _recent_other_chats(self._vault, exclude_slug=chat_slug, limit=_RECALL_CROSS_CHAT_LIMIT):
                other_graph = build_session_graph(other.messages)
                cross_chat += [
                    (node_id, attrs["kind"], text, other.slug)
                    for node_id, attrs in other_graph.nodes(data=True)
                    if (text := _recall_node_text(attrs["kind"], attrs["data"]))
                ]
        all_candidates = candidates + cross_chat
        if not all_candidates:
            return ToolResult(text="(nothing to recall yet)", raw=[])

        vectors = self._chroma.embed_texts(
            [query] + [text for _, _, text, _ in all_candidates],
            priority="interactive", max_wait=_RECALL_LEASE_MAX_WAIT,
        )
        if vectors is not None:
            query_vec, candidate_vecs = vectors[0], vectors[1:]

            def _score(candidate: tuple[str, str, str, str | None], vec: list[float]) -> float:
                base = _cosine(query_vec, vec)
                return base if candidate[3] is None else base * _RECALL_CROSS_CHAT_DISCOUNT

            ranked = [
                c for c, _ in sorted(zip(all_candidates, candidate_vecs), key=lambda cv: -_score(cv[0], cv[1]))
            ]
        else:
            # Lease denied or the embed call itself failed -- degrade to
            # recency, don't wait or fail the turn. networkx preserves node
            # insertion order; build_session_graph() adds nodes in
            # chat.messages order, so reversed() is newest-first. Cross-chat
            # candidates are dropped in this path rather than guessed at --
            # without embeddings there's no principled way to interleave
            # cross-chat recency against a discount weight.
            ranked = list(reversed(candidates))

        packed = _pack_within_budget(ranked, remaining_budget)
        if not packed:
            return ToolResult(text="(nothing found)", raw=[])
        text = "\n\n".join(
            wrap_untrusted(
                f"recalled-{kind}" if slug is None else f"recalled-{kind}-from-chat-{slug}", t,
            )
            for _, kind, t, slug in packed
        )
        return ToolResult(text=text, raw=[
            {"node_id": nid, "kind": kind, "chat_slug": slug} for nid, kind, _, slug in packed
        ])


_RECALL_LEASE_MAX_WAIT = 0.5  # fail fast on contention -- a live turn is waiting, unlike background indexing
_RECALL_CROSS_CHAT_LIMIT = 8  # cap: only the N most-recently-modified OTHER chats get graph-rebuilt + embedded per RECALL call
_RECALL_CROSS_CHAT_DISCOUNT = 0.7  # "a lower grade of attention" -- an in-chat match wins unless a cross-chat one is substantially more relevant


def _recent_other_chats(vault: VaultService, *, exclude_slug: str, limit: int) -> list[Chat]:
    # `list_chats()` fully parses every `.sess` file in the vault just to
    # read `modified_at` off each -- the cap below only bounds the expensive
    # part (graph rebuild + embedding per chat), not this listing step
    # itself. Fine at today's vault-chat-count scale; if this listing ever
    # shows up as real per-turn latency, the fix is a lightweight
    # slug+modified_at-only listing, not a smaller cap.
    others = [c for c in vault.list_chats() if c.slug != exclude_slug]
    others.sort(key=lambda c: c.modified_at, reverse=True)
    return others[:limit]


def _recall_node_text(kind: str, data) -> str:
    if kind == "turn":
        return data.content.value
    if kind == "tool_call":
        return data.result or ""
    if kind == "thought":
        return data.thought
    if kind == "claim":
        return data.claim_text
    return ""


def _cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom else 0.0


def _pack_within_budget(
    ranked: list[tuple[str, str, str, str | None]], remaining_budget: int,
) -> list[tuple[str, str, str, str | None]]:
    """Greedily packs ranked candidates until the budget is used up --
    proactively self-limiting, not relying on ChatAgent's post-hoc context-
    overflow check to fail the whole turn if RECALL returned too much."""
    packed: list[tuple[str, str, str, str | None]] = []
    used = 0
    for candidate in ranked:
        cost = len(candidate[2]) // 4
        if used + cost > remaining_budget:
            continue  # doesn't fit -- a smaller, lower-ranked candidate still might
        packed.append(candidate)
        used += cost
    return packed
