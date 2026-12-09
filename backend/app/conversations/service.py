from __future__ import annotations

import math
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select, update

from app.conversations.observability import LangSmithObserver, estimate_cost_usd
from app.conversations.workflow import PROMPT_VERSION, ConversationState, ConversationWorkflow
from app.database.connection import SessionLocal
from app.database.models import (
    AIExecution,
    Conversation,
    ConversationCitation,
    ConversationMessage,
    Document,
    DocumentChunk,
    MessageFeedback,
)
from app.security.audit import record_audit
from app.security.context import AuthContext
from app.security.policies import document_access_clause


REDACTED_ANSWER = "This answer is no longer available because its source access changed."


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")


def _normalise(value: str) -> str:
    return " ".join(value.split())


class ConversationService:
    def __init__(self, rag_service=None, observer: LangSmithObserver | None = None):
        self.rag_service = rag_service
        self.observer = observer or LangSmithObserver()
        self.workflow = ConversationWorkflow(rag_service, self._persist_result) if rag_service is not None else None

    @staticmethod
    def _conversation(session, context: AuthContext, conversation_id: str, *, lock: bool = False) -> Conversation:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == context.organization_id,
            Conversation.owner_user_id == context.user_id,
        )
        if lock:
            statement = statement.with_for_update()
        conversation = session.execute(statement).scalar_one_or_none()
        if conversation is None:
            raise _not_found()
        return conversation

    @staticmethod
    def _conversation_dict(conversation: Conversation, message_count: int = 0) -> dict:
        return {
            "id": conversation.id,
            "title": conversation.title,
            "message_count": message_count,
            "last_message_at": conversation.last_message_at,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
        }

    def create(self, context: AuthContext, title: str | None = None) -> dict:
        conversation = Conversation(
            id=_id("conv"),
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            title=(title or "New conversation").strip()[:160],
        )
        with SessionLocal.begin() as session:
            session.add(conversation)
            record_audit(session, context, "conversation.created", "conversation", conversation.id)
        return self._conversation_dict(conversation)

    def list(self, context: AuthContext, *, search: str | None, page: int, page_size: int) -> dict:
        filters = [
            Conversation.organization_id == context.organization_id,
            Conversation.owner_user_id == context.user_id,
        ]
        if search:
            filters.append(Conversation.title.ilike(f"%{search}%"))
        with SessionLocal() as session:
            total = session.scalar(select(func.count(Conversation.id)).where(*filters)) or 0
            message_counts = (
                select(ConversationMessage.conversation_id, func.count(ConversationMessage.id).label("message_count"))
                .group_by(ConversationMessage.conversation_id)
                .subquery()
            )
            rows = session.execute(
                select(Conversation, func.coalesce(message_counts.c.message_count, 0))
                .outerjoin(message_counts, message_counts.c.conversation_id == Conversation.id)
                .where(*filters)
                .order_by(desc(func.coalesce(Conversation.last_message_at, Conversation.created_at)), Conversation.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            return {
                "items": [self._conversation_dict(conversation, int(count)) for conversation, count in rows],
                "total": total,
                "page": page,
                "page_size": page_size,
                "pages": math.ceil(total / page_size) if total else 0,
            }

    def rename(self, context: AuthContext, conversation_id: str, title: str) -> dict:
        with SessionLocal.begin() as session:
            conversation = self._conversation(session, context, conversation_id, lock=True)
            conversation.title = title.strip()[:160]
            record_audit(session, context, "conversation.renamed", "conversation", conversation.id)
        return self.get(context, conversation_id)

    def delete(self, context: AuthContext, conversation_id: str) -> None:
        with SessionLocal.begin() as session:
            conversation = self._conversation(session, context, conversation_id, lock=True)
            message_count = session.scalar(
                select(func.count(ConversationMessage.id)).where(ConversationMessage.conversation_id == conversation.id)
            ) or 0
            record_audit(
                session,
                context,
                "conversation.deleted",
                "conversation",
                conversation.id,
                {"message_count": message_count},
            )
            session.execute(
                update(AIExecution)
                .where(AIExecution.conversation_id == conversation.id)
                .values(conversation_id=None, retrieval_query=None)
            )
            session.delete(conversation)

    @staticmethod
    def _citation_rows(session, message_ids: list[str]) -> dict[str, list[ConversationCitation]]:
        if not message_ids:
            return {}
        rows = session.execute(
            select(ConversationCitation)
            .where(ConversationCitation.message_id.in_(message_ids))
            .order_by(ConversationCitation.message_id, ConversationCitation.position)
        ).scalars().all()
        grouped: dict[str, list[ConversationCitation]] = {}
        for row in rows:
            grouped.setdefault(row.message_id, []).append(row)
        return grouped

    @staticmethod
    def _accessible_citations(session, context: AuthContext, citations: list[ConversationCitation]) -> bool:
        if not citations:
            return True
        if any(citation.document_id is None or citation.chunk_id is None for citation in citations):
            return False
        chunk_ids = [citation.chunk_id for citation in citations]
        rows = session.execute(
            select(DocumentChunk.id, DocumentChunk.content)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.id.in_(chunk_ids),
                Document.processing_status.in_(("ready", "needs_review")),
                document_access_clause(context),
            )
        ).all()
        content = {chunk_id: value for chunk_id, value in rows}
        return len(content) == len(set(chunk_ids)) and all(
            _normalise(citation.quote) in _normalise(content.get(citation.chunk_id, ""))
            for citation in citations
        )

    def _message_dict(
        self,
        session,
        context: AuthContext,
        message: ConversationMessage,
        citations: list[ConversationCitation],
    ) -> dict:
        safe = message.role == "user" or self._assistant_safe(session, context, message, citations)
        redacted = message.role == "assistant" and not safe
        feedback = session.execute(
            select(MessageFeedback).where(MessageFeedback.message_id == message.id, MessageFeedback.user_id == context.user_id)
        ).scalar_one_or_none()
        return {
            "id": message.id,
            "sequence": message.sequence,
            "role": message.role,
            "content": REDACTED_ANSWER if redacted else message.content,
            "status": message.generation_status,
            "model": message.model,
            "prompt_version": message.prompt_version,
            "retrieval_query": message.retrieval_query if message.role == "assistant" else None,
            "rewrite_performed": message.rewrite_performed,
            "duration_ms": message.duration_ms,
            "redacted": redacted,
            "citations": [] if redacted else [
                {
                    "id": citation.id,
                    "source_id": citation.source_id_snapshot,
                    "document_id": citation.document_id,
                    "document_title": citation.document_title_snapshot,
                    "chunk_index": citation.chunk_index_snapshot,
                    "quote": citation.quote,
                    "page_number": citation.page_number,
                    "section": citation.section,
                }
                for citation in citations
            ],
            "feedback": None if feedback is None else {"category": feedback.category, "comment": feedback.comment},
            "created_at": message.created_at,
        }

    def _assistant_safe(
        self,
        session,
        context: AuthContext,
        message: ConversationMessage,
        citations: list[ConversationCitation],
    ) -> bool:
        if message.role != "assistant":
            return True
        if message.generation_status == "completed":
            return bool(citations) and self._accessible_citations(session, context, citations)
        generic_answers = {
            "No relevant information found.",
            "I don't have sufficient information.",
            "Unable to verify the source references.",
            "The answer could not be completed. Please try again.",
        }
        return not citations and message.content in generic_answers

    def get(self, context: AuthContext, conversation_id: str) -> dict:
        with SessionLocal() as session:
            conversation = self._conversation(session, context, conversation_id)
            messages = session.execute(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation.id)
                .order_by(ConversationMessage.sequence)
            ).scalars().all()
            grouped = self._citation_rows(session, [message.id for message in messages])
            return {
                **self._conversation_dict(conversation, len(messages)),
                "messages": [
                    self._message_dict(session, context, message, grouped.get(message.id, []))
                    for message in messages
                ],
            }

    def _safe_history(self, context: AuthContext, conversation_id: str, before_sequence: int) -> list[dict]:
        with SessionLocal() as session:
            messages = session.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.sequence < before_sequence,
                    ConversationMessage.generation_status.in_(("completed", "insufficient", "citation_failed")),
                )
                .order_by(desc(ConversationMessage.sequence))
                .limit(12)
            ).scalars().all()[::-1]
            grouped = self._citation_rows(session, [message.id for message in messages])
            history: list[dict] = []
            characters = 0
            for message in reversed(messages):
                citations = grouped.get(message.id, [])
                if message.role == "assistant" and not self._assistant_safe(session, context, message, citations):
                    continue
                if characters + len(message.content) > 12_000:
                    continue
                history.append({"role": message.role, "content": message.content})
                characters += len(message.content)
                if len(history) >= 8:
                    break
            return history[::-1]

    def ask(self, context: AuthContext, conversation_id: str, question: str, k: int, idempotency_key: str) -> dict:
        with SessionLocal.begin() as session:
            conversation = self._conversation(session, context, conversation_id, lock=True)
            existing = session.execute(
                select(ConversationMessage).where(
                    ConversationMessage.conversation_id == conversation.id,
                    ConversationMessage.idempotency_key == idempotency_key,
                )
            ).scalar_one_or_none()
            if existing is not None:
                assistant = session.execute(
                    select(ConversationMessage).where(
                        ConversationMessage.conversation_id == conversation.id,
                        ConversationMessage.sequence == existing.sequence + 1,
                    )
                ).scalar_one_or_none()
                if assistant is None or assistant.generation_status == "pending":
                    raise HTTPException(status_code=409, detail="This question is still being processed")
                grouped = self._citation_rows(session, [assistant.id])
                return self._message_dict(session, context, assistant, grouped.get(assistant.id, []))

            pending = session.execute(
                select(ConversationMessage.id).where(
                    ConversationMessage.conversation_id == conversation.id,
                    ConversationMessage.role == "assistant",
                    ConversationMessage.generation_status == "pending",
                )
            ).scalar_one_or_none()
            if pending is not None:
                raise HTTPException(status_code=409, detail="Wait for the current answer to finish")
            if self.workflow is None:
                raise RuntimeError("Conversation workflow is not configured")

            sequence = session.scalar(
                select(func.coalesce(func.max(ConversationMessage.sequence), 0)).where(
                    ConversationMessage.conversation_id == conversation.id
                )
            ) or 0
            now = datetime.now(timezone.utc)
            user_message = ConversationMessage(
                id=_id("msg"), conversation_id=conversation.id, organization_id=context.organization_id,
                owner_user_id=context.user_id, sequence=sequence + 1, role="user", content=question.strip(),
                generation_status="completed", idempotency_key=idempotency_key,
            )
            assistant_message = ConversationMessage(
                id=_id("msg"), conversation_id=conversation.id, organization_id=context.organization_id,
                owner_user_id=context.user_id, sequence=sequence + 2, role="assistant", content="",
                generation_status="pending", prompt_version=PROMPT_VERSION,
            )
            session.add_all([user_message, assistant_message])
            conversation.last_message_at = now
            if conversation.title == "New conversation":
                conversation.title = question.strip().replace("\n", " ")[:80]
            record_audit(session, context, "conversation.message.created", "conversation", conversation.id)

        history = self._safe_history(context, conversation_id, user_message.sequence)
        started = perf_counter()
        state: ConversationState = {
            "context": context,
            "conversation_id": conversation_id,
            "user_message_id": user_message.id,
            "assistant_message_id": assistant_message.id,
            "question": question,
            "k": k,
            "history": history,
            "stage_metrics": {},
            "started_at": started,
        }
        try:
            final_state = self.workflow.invoke(state)
        except Exception as exc:
            self._persist_failure(state, type(exc).__name__, round((perf_counter() - started) * 1000))
            raise RuntimeError("Conversation answer generation failed") from exc
        return self.get(context, conversation_id)["messages"][-1]

    def _persist_result(self, state: ConversationState) -> None:
        result = state["result"]
        metadata = result.get("_metadata", {})
        duration_ms = round((perf_counter() - state["started_at"]) * 1000)
        input_tokens = metadata.get("input_tokens")
        output_tokens = metadata.get("output_tokens")
        total_tokens = metadata.get("total_tokens")
        model = metadata.get("model")
        cost = estimate_cost_usd(model, input_tokens, output_tokens)
        try:
            trace_reference = self.observer.record(state)
        except Exception:
            trace_reference = None
            state.setdefault("stage_metrics", {})["langsmith"] = {"status": "failed", "duration_ms": None}
        with SessionLocal.begin() as session:
            assistant = session.get(ConversationMessage, state["assistant_message_id"])
            if assistant is None or assistant.generation_status != "pending":
                raise RuntimeError("Pending assistant message is unavailable")
            assistant.content = result["answer"]
            assistant.generation_status = state["status"]
            assistant.model = model
            assistant.prompt_version = PROMPT_VERSION
            assistant.retrieval_query = state["retrieval_query"]
            assistant.rewrite_performed = state.get("rewrite_performed", False)
            assistant.input_tokens = input_tokens
            assistant.output_tokens = output_tokens
            assistant.total_tokens = total_tokens
            assistant.estimated_cost_usd = cost
            assistant.duration_ms = duration_ms
            assistant.metadata_json = {"stage_metrics": state.get("stage_metrics", {})}

            sources = {source["id"]: source for source in result.get("retrieved_sources", [])}
            for position, citation in enumerate(result.get("citations", []), start=1):
                source = sources[citation["source_id"]]
                session.add(ConversationCitation(
                    id=_id("cite"),
                    message_id=assistant.id,
                    document_id=source["document_id"],
                    chunk_id=source["id"],
                    position=position,
                    source_id_snapshot=source["id"],
                    document_title_snapshot=source["title"],
                    chunk_index_snapshot=source["chunk_index"],
                    quote=citation["quote"],
                    page_number=source.get("page_number"),
                    section=source.get("section"),
                ))
            session.add(AIExecution(
                id=_id("exec"), organization_id=state["context"].organization_id, user_id=state["context"].user_id,
                conversation_id=state["conversation_id"], user_message_id=state["user_message_id"],
                assistant_message_id=assistant.id, status=state["status"], model=model,
                prompt_version=PROMPT_VERSION, rewrite_performed=state.get("rewrite_performed", False),
                retrieval_query=state["retrieval_query"], stage_metrics=state.get("stage_metrics", {}),
                source_count=len(result.get("retrieved_sources", [])), citation_count=len(result.get("citations", [])),
                input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total_tokens,
                estimated_cost_usd=cost, duration_ms=duration_ms, trace_reference=trace_reference,
            ))

    def _persist_failure(self, state: ConversationState, error_code: str, duration_ms: int) -> None:
        with SessionLocal.begin() as session:
            assistant = session.get(ConversationMessage, state["assistant_message_id"])
            if assistant is not None and assistant.generation_status == "pending":
                assistant.content = "The answer could not be completed. Please try again."
                assistant.generation_status = "failed"
                assistant.error_code = error_code[:64]
                assistant.duration_ms = duration_ms
            session.add(AIExecution(
                id=_id("exec"), organization_id=state["context"].organization_id, user_id=state["context"].user_id,
                conversation_id=state["conversation_id"], user_message_id=state["user_message_id"],
                assistant_message_id=state["assistant_message_id"], status="failed", model=None,
                prompt_version=PROMPT_VERSION, rewrite_performed=state.get("rewrite_performed", False),
                retrieval_query=state.get("retrieval_query"), stage_metrics=state.get("stage_metrics", {}),
                source_count=0, citation_count=0, duration_ms=duration_ms, error_code=error_code[:64],
            ))

    def citation(self, context: AuthContext, conversation_id: str, citation_id: str) -> dict:
        with SessionLocal() as session:
            conversation = self._conversation(session, context, conversation_id)
            citation = session.execute(
                select(ConversationCitation)
                .join(ConversationMessage, ConversationMessage.id == ConversationCitation.message_id)
                .where(
                    ConversationCitation.id == citation_id,
                    ConversationMessage.conversation_id == conversation.id,
                )
            ).scalar_one_or_none()
            if citation is None or not self._accessible_citations(session, context, [citation]):
                raise HTTPException(status_code=404, detail="Citation not found")
            return {
                "id": citation.id, "source_id": citation.source_id_snapshot,
                "document_id": citation.document_id, "document_title": citation.document_title_snapshot,
                "chunk_index": citation.chunk_index_snapshot, "quote": citation.quote,
                "page_number": citation.page_number, "section": citation.section,
            }

    def feedback(self, context: AuthContext, conversation_id: str, message_id: str, category: str, comment: str | None) -> dict:
        with SessionLocal.begin() as session:
            conversation = self._conversation(session, context, conversation_id)
            message = session.execute(
                select(ConversationMessage).where(
                    ConversationMessage.id == message_id,
                    ConversationMessage.conversation_id == conversation.id,
                    ConversationMessage.role == "assistant",
                )
            ).scalar_one_or_none()
            if message is None:
                raise HTTPException(status_code=404, detail="Assistant message not found")
            feedback = session.execute(
                select(MessageFeedback).where(MessageFeedback.message_id == message.id, MessageFeedback.user_id == context.user_id)
            ).scalar_one_or_none()
            if feedback is None:
                feedback = MessageFeedback(
                    id=_id("feedback"), message_id=message.id, conversation_id=conversation.id,
                    organization_id=context.organization_id, user_id=context.user_id,
                    category=category, comment=comment,
                )
                session.add(feedback)
            else:
                feedback.category = category
                feedback.comment = comment
            record_audit(session, context, "conversation.feedback.recorded", "conversation", conversation.id, {"category": category})
        return {"category": feedback.category, "comment": feedback.comment}
