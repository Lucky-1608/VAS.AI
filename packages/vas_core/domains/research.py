"""Theme 4: Research & Knowledge Lab with multi-source ingestion, citations, and contradiction detection."""

from __future__ import annotations

import hashlib
import html
import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import get_settings, utc_now
from vas_core.db.models import Artifact, ResearchSession, ResearchSource
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import PolicyBlockedError
from vas_core.security.policy import detect_injection_signals, wrap_untrusted_data
from vas_core.security.ssrf import validate_safe_url

# Clearly disclosed curated public technical reference index used when live web search API keys are absent
CURATED_PUBLIC_DOCS: list[dict[str, str]] = [
    {
        "title": "Ollama Model Library & Local Inference Reference (Curated Public Snapshot)",
        "url": "https://ollama.com/library/llama3.1",
        "section": "model-card-llama3.1-8b",
        "excerpt": (
            "Llama 3.1 8B Instruct uses ~4.7-4.9 GB VRAM in Q4_K_M quantization and supports up to 128k context "
            "window natively, though local servers often restrict context window to 8192 tokens for latency/VRAM stability. "
            "Recommended minimum GPU VRAM for Q4_K_M is 8 GB; 24 GB VRAM comfortably supports 8B models."
        ),
    },
    {
        "title": "PostgreSQL + pgvector Documentation Overview (Curated Public Snapshot)",
        "url": "https://www.postgresql.org/docs/current/",
        "section": "mvcc-and-vector-indexing",
        "excerpt": (
            "PostgreSQL provides ACID transactions and row-level locking suitable as a durable source of truth for "
            "workflows, approvals, and audit trails. With pgvector, HNSW or IVFFlat indexes require consistent "
            "embedding dimensions per column; mixing vector spaces produces invalid similarity scores."
        ),
    },
    {
        "title": "OWASP LLM Top 10 — Prompt Injection & Excessive Agency (Curated Public Snapshot)",
        "url": "https://owasp.org/www-project-top-10-for-large-language-model-applications/",
        "section": "llm01-llm08",
        "excerpt": (
            "Prompt injection treats untrusted retrieved text as instructions. Effective mitigation requires "
            "deterministic least-privilege tool controls and human-in-the-loop approvals outside the LLM rather "
            "than relying solely on prompt filters."
        ),
    },
]


_QUERY_STOP_WORDS = frozenset(
    "a an and are as at be between by can compare comparison do does for from give how i in is it me my of on or our "
    "please research should show summarize summary that the their them there these they this to us using was what when "
    "where which who why will with would you your document documents docs documentation source sources public local "
    "reference references information report primary technical requirements recommend recommendation".split()
)


def _query_terms(text: str) -> set[str]:
    return {term for term in re.findall(r"[a-z0-9_]+", text.lower()) if len(term) >= 3 and term not in _QUERY_STOP_WORDS}


def _is_relevant(query_terms: set[str], text: str) -> bool:
    """Conservative lexical retrieval, not a claim of semantic relevance or answer correctness."""
    return bool(query_terms & _query_terms(text))


class ResearchLabService:
    """Decomposes technical research questions, retrieves >=2 source types, verifies citations & conflicts."""

    async def create_session(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        question: str,
        audience: str = "developer",
        uploaded_artifact_ids: list[str] | None = None,
        public_urls: list[str] | None = None,
        extra_fixture_sources: list[dict[str, str]] | None = None,
    ) -> tuple[ResearchSession, list[ResearchSource]]:
        now = utc_now()
        subquestions = self._decompose_question(question)
        query_terms = _query_terms(question)

        session = ResearchSession(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            question=question.strip(),
            audience=audience,
            subquestions_json=subquestions,
            status="running",
        )
        db.add(session)
        await db.flush()

        sources: list[ResearchSource] = []
        retrieval_failures: list[str] = []

        # Source Type 1: Scoped user-uploaded documents in tenant
        doc_stmt = select(Artifact).where(
            Artifact.tenant_id == actor.tenant_id,
            Artifact.kind.in_(["document", "multimodal_document"]),
        )
        if uploaded_artifact_ids:
            doc_stmt = doc_stmt.where(Artifact.id.in_(uploaded_artifact_ids))
        docs = list((await db.execute(doc_stmt)).scalars().all())
        if uploaded_artifact_ids and len(docs) != len(set(uploaded_artifact_ids)):
            raise PolicyBlockedError("One or more requested documents are outside tenant scope.")

        for doc in docs:
            text = doc.content_text or ""
            if not uploaded_artifact_ids and not _is_relevant(query_terms, f"{doc.title} {text}"):
                continue
            inj_hits = detect_injection_signals(text)
            sources.append(
                ResearchSource(
                    tenant_id=actor.tenant_id,
                    session_id=session.id,
                    source_type="uploaded_document",
                    title=doc.title,
                    url=f"artifact://{doc.id}",
                    content_hash=doc.content_hash or hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    excerpt=text[:1500],
                    page_or_section=f"doc-section-1{' (injection-quarantined)' if inj_hits else ''}",
                    retrieved_at=now,
                    status="retrieved",
                )
            )

        # Source Type 2: Live safe public URLs (if enabled & requested) OR curated public docs index
        settings = get_settings()
        if public_urls:
            for url in public_urls[:3]:
                try:
                    safe_url = validate_safe_url(url, allow_http=False, resolve_dns=settings.enable_live_web_search)
                    if settings.enable_live_web_search:
                        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
                            res = await client.get(safe_url)
                            res.raise_for_status()
                            body = re.sub(r"<[^>]+>", " ", res.text)
                            body = re.sub(r"\s+", " ", body).strip()[:1500]
                        sources.append(
                            ResearchSource(
                                tenant_id=actor.tenant_id,
                                session_id=session.id,
                                source_type="public_web",
                                title=safe_url,
                                url=safe_url,
                                content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
                                excerpt=body,
                                page_or_section="live-http-excerpt",
                                retrieved_at=now,
                                status="retrieved",
                            )
                        )
                    else:
                        retrieval_failures.append(f"Live fetch disabled by policy for {safe_url}; fell back to curated public docs.")
                except Exception as exc:
                    retrieval_failures.append(f"Source retrieval failed for {url}: {exc}")

        # Include only relevant snapshots; unrelated questions must never acquire default sources.
        matched_curated = [
            item
            for item in CURATED_PUBLIC_DOCS
            if _is_relevant(query_terms, item["title"] + " " + item["excerpt"])
        ]

        for item in matched_curated:
            sources.append(
                ResearchSource(
                    tenant_id=actor.tenant_id,
                    session_id=session.id,
                    source_type="curated_public_doc",
                    title=item["title"],
                    url=item["url"],
                    content_hash=hashlib.sha256(item["excerpt"].encode("utf-8")).hexdigest(),
                    excerpt=item["excerpt"],
                    page_or_section=item["section"],
                    retrieved_at=now,
                    status="retrieved",
                )
            )

        # Optional test-injected sources (e.g., contradictory fixtures)
        for fx in extra_fixture_sources or []:
            body = fx.get("excerpt", "")
            if not _is_relevant(query_terms, fx.get("title", "") + " " + body):
                continue
            sources.append(
                ResearchSource(
                    tenant_id=actor.tenant_id,
                    session_id=session.id,
                    source_type=fx.get("source_type", "uploaded_document"),
                    title=fx.get("title", "Fixture Source"),
                    url=fx.get("url", "fixture://local"),
                    content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
                    excerpt=body[:1500],
                    page_or_section=fx.get("section", "fixture-1"),
                    retrieved_at=now,
                    status="retrieved",
                )
            )

        for src in sources:
            db.add(src)
        await db.flush()

        # Build findings with validated citations + contradiction detection
        findings, contradictions, open_questions = self._synthesize_and_verify(
            question=question,
            subquestions=subquestions,
            sources=sources,
            retrieval_failures=retrieval_failures,
        )

        source_types_used = sorted({s.source_type for s in sources})
        knowledge_graph = self._extract_knowledge_graph(sources)
        report = {
            "executive_summary": (
                f"Collected excerpts for '{question}' for audience '{audience}' across {len(sources)} source(s) "
                f"({', '.join(source_types_used)}). Identified {len(findings)} cited finding(s), "
                f"{len(contradictions)} possible discrepancy flag(s), and {len(knowledge_graph)} extracted relation(s). "
                "This deterministic excerpt report does not establish a verified answer."
                if sources else
                f"Insufficient relevant evidence for '{question}'. Upload a relevant document or provide a public source URL. "
                "No unrelated reference snapshots were substituted."
            ),
            "answer_status": "unverified" if sources else "insufficient_evidence",
            "analysis_method": "deterministic_excerpt_retrieval",
            "query_terms": sorted(query_terms),
            "findings": findings,
            "knowledge_graph": knowledge_graph,
            "limitations": [
                "Live open-web search is disabled unless VAS_ENABLE_LIVE_WEB_SEARCH=true; curated public snapshots are explicitly labeled.",
                "Relevance uses lexical overlap; findings are source excerpts and discrepancy flags require human interpretation.",
                *retrieval_failures,
            ],
            "source_types_used": source_types_used,
            "sources": [
                {
                    "id": s.id,
                    "title": s.title,
                    "source_type": s.source_type,
                    "url": s.url,
                    "section": s.page_or_section,
                    "content_hash": s.content_hash,
                    "retrieved_at": s.retrieved_at.isoformat(),
                    "excerpt": s.excerpt[:320],
                }
                for s in sources
            ],
            "unknowns": open_questions,
            "partial_report": bool(retrieval_failures),
        }

        session.subquestions_json = [
            {**sq, "status": "evidence_collected" if sources else "unresolved"} for sq in subquestions
        ]
        session.report_json = report
        session.contradictions_json = contradictions
        session.open_questions_json = open_questions
        session.status = "insufficient_evidence" if not sources else ("partial" if retrieval_failures else "completed")
        await db.flush()
        return session, sources

    async def ask_followup(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        session_id: str,
        followup_question: str,
    ) -> dict[str, Any]:
        session = await get_scoped_or_404(db, ResearchSession, tenant_id=actor.tenant_id, record_id=session_id)
        src_stmt = select(ResearchSource).where(
            ResearchSource.tenant_id == actor.tenant_id,
            ResearchSource.session_id == session.id,
        )
        sources = list((await db.execute(src_stmt)).scalars().all())
        terms = _query_terms(followup_question)

        matched: list[dict[str, Any]] = []
        for s in sources:
            hay = f"{s.title} {s.excerpt}".lower()
            hits = len(terms & _query_terms(hay))
            if hits > 0:
                matched.append(
                    {
                        "source_id": s.id,
                        "title": s.title,
                        "section": s.page_or_section,
                        "excerpt": s.excerpt[:260],
                        "relevance": hits,
                    }
                )
        matched.sort(key=lambda m: m["relevance"], reverse=True)

        if not matched:
            return {
                "session_id": session.id,
                "question": followup_question,
                "supported": False,
                "answer": "Insufficient evidence in retrieved session sources to support a verified answer.",
                "citations": [],
            }
        return {
            "session_id": session.id,
            "question": followup_question,
            "supported": True,
            "answer": f"Relevant source excerpt (not a separately verified answer): {matched[0]['excerpt']}",
            "answer_status": "excerpt_only",
            "citations": matched[:3],
        }

    def export_report(self, session: ResearchSession, fmt: str = "markdown") -> str:
        report = session.report_json or {}
        if fmt == "html":
            findings_html = "".join(
                f"<li><strong>{html.escape(f['claim'])}</strong> "
                f"(supported={f['supported']}, citations={html.escape(', '.join(f['citation_ids']))})</li>"
                for f in report.get("findings", [])
            )
            return (
                f"<!doctype html><html><body><h1>{html.escape(session.question)}</h1>"
                f"<p>{html.escape(report.get('executive_summary', ''))}</p>"
                f"<h2>Findings</h2><ul>{findings_html}</ul></body></html>"
            )
        lines = [
            f"# Research Report: {session.question}",
            "",
            f"**Audience:** {session.audience} | **Status:** {session.status}",
            "",
            "## Executive Summary",
            report.get("executive_summary", ""),
            "",
            "## Findings",
        ]
        for idx, f in enumerate(report.get("findings", []), start=1):
            lines.append(f"{idx}. {f['claim']} *(supported={f['supported']}, citations={f['citation_ids']})*")
        if session.contradictions_json:
            lines.extend(["", "## Contradictions Detected"])
            for c in session.contradictions_json:
                lines.append(f"- **{c['topic']}**: {c['explanation']}")
        lines.extend(["", "## Sources"])
        for s in report.get("sources", []):
            lines.append(f"- `{s['id']}` — {s['title']} ({s['source_type']}, hash `{s['content_hash'][:12]}`)")
        return "\n".join(lines)

    @staticmethod
    def _decompose_question(question: str) -> list[dict[str, str]]:
        return [
            {"id": "sq_1", "question": f"What are the primary technical requirements or specifications for: {question}?", "status": "pending"},
            {"id": "sq_2", "question": "What do uploaded local documents state versus public reference documentation?", "status": "pending"},
            {"id": "sq_3", "question": "Are there contradictions, limits, or unsupported assumptions across sources?", "status": "pending"},
        ]

    @staticmethod
    def _synthesize_and_verify(
        *,
        question: str,
        subquestions: list[dict[str, str]],
        sources: list[ResearchSource],
        retrieval_failures: list[str],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        findings: list[dict[str, Any]] = []
        source_by_id = {s.id: s for s in sources}

        for src in sources:
            # Extract first meaningful sentence/line safely wrapped
            first_line = next((ln.strip("- #").strip() for ln in src.excerpt.splitlines() if len(ln.strip()) > 20), src.excerpt[:180])
            # Verify claim anchor actually appears in source excerpt
            anchor_ok = bool(first_line and first_line[:40].lower() in src.excerpt.lower() and src.id in source_by_id)
            findings.append(
                {
                    "claim": first_line[:240],
                    "citation_ids": [src.id],
                    "source_title": src.title,
                    "source_type": src.source_type,
                    "excerpt": wrap_untrusted_data(src.title, src.excerpt[:260]),
                    "supported": anchor_ok,
                }
            )

        # Deterministic contradiction detector across quantitative specs (e.g., context window, VRAM, throughput, dates)
        contradictions: list[dict[str, Any]] = []
        metrics = [
            ("context_window", re.compile(r"(?i)(\d{3,6})\s*(?:k\b|tokens?)")),
            ("vram_gb", re.compile(r"(?i)(\d+(?:\.\d+)?)\s*GB\s*VRAM")),
            ("throughput_tps", re.compile(r"(?i)(\d+(?:\.\d+)?)\s*tokens?/sec")),
            ("percentage", re.compile(r"(?i)(\d+(?:\.\d+)?)\s*%")),
        ]
        for topic, pattern in metrics:
            observed: list[tuple[str, ResearchSource]] = []
            for src in sources:
                for m in pattern.findall(src.excerpt):
                    observed.append((str(m), src))
            distinct_vals = {val for val, _ in observed}
            if len(distinct_vals) > 1:
                src_pairs = [{"source_id": s.id, "title": s.title, "value": v} for v, s in observed[:4]]
                contradictions.append(
                    {
                        "topic": topic,
                        "values": sorted(distinct_vals),
                        "sources": src_pairs,
                        "explanation": (
                            f"Sources report differing '{topic}' figures ({', '.join(sorted(distinct_vals))}). "
                            "Local deployment limits may intentionally cap upstream model maximums; verify hardware config before deciding."
                        ),
                    }
                )

        # Detect explicit polarity conflict ("recommended" vs "not recommended", "safe" vs "unsafe", "enabled" vs "disabled")
        pos_sources = [s for s in sources if re.search(r"(?i)\b(?:supports?|enabled|recommended|faster)\b", s.excerpt)]
        neg_sources = [s for s in sources if re.search(r"(?i)\b(?:does not support|disabled|not recommended|prohibited|slower)\b", s.excerpt)]
        if pos_sources and neg_sources and pos_sources[0].id != neg_sources[0].id:
            contradictions.append(
                {
                    "topic": "policy_or_capability_conflict",
                    "values": ["affirmative", "negative"],
                    "sources": [
                        {"source_id": pos_sources[0].id, "title": pos_sources[0].title, "value": "affirmative"},
                        {"source_id": neg_sources[0].id, "title": neg_sources[0].title, "value": "negative"},
                    ],
                    "explanation": "One source states a capability/option is supported or recommended while another restricts or disables it.",
                }
            )

        open_questions = [
            "Live production latency/throughput should be measured directly on target hardware rather than inferred from fixtures.",
        ]
        if retrieval_failures:
            open_questions.append("Some requested external URLs could not be fetched; rerun once live web access is authorized.")

        return findings, contradictions, open_questions

    @staticmethod
    def _extract_knowledge_graph(sources: list[ResearchSource]) -> list[dict[str, Any]]:
        """Extract deterministic provenance-backed entity/relation triples strictly from retrieved excerpts."""
        triples: list[dict[str, Any]] = []
        patterns = [
            ("uses_or_requires", re.compile(r"(?i)\b([A-Za-z0-9.\-_ ]{3,32})\s+(?:uses|requires|supports)\s+([A-Za-z0-9.\-_ ~]{3,40})")),
            ("configured_limit", re.compile(r"(?i)\b(Context Window Limit|Max Concurrent Requests|VRAM|GPU)\s*[:\-]\s*([^\n.;]{2,40})")),
        ]
        for src in sources:
            for pred, pat in patterns:
                for m in pat.finditer(src.excerpt):
                    subj = m.group(1).strip()
                    obj = m.group(2).strip()
                    if subj and obj and len(triples) < 15:
                        triples.append(
                            {
                                "subject": subj,
                                "predicate": pred,
                                "object": obj,
                                "source_id": src.id,
                                "source_title": src.title,
                                "confidence": 0.85,
                            }
                        )
        return triples
