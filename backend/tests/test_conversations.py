from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import delete

from app.conversations.analytics import AnalyticsService
from app.conversations.service import ConversationService, REDACTED_ANSWER
from app.database.models import (
    AIExecution,
    Conversation,
    ConversationCitation,
    ConversationMessage,
    DocumentAccessGrant,
)
from app.security.context import AppRole, AuthContext


def context(user_id: str, role: AppRole = AppRole.MEMBER, organization_id: str = "org_a") -> AuthContext:
    return AuthContext(user_id=user_id, organization_id=organization_id, role=role)


def seed_conversation(session_factory, *, owner: str = "viewer") -> str:
    conversation_id = "conv_history"
    with session_factory.begin() as session:
        session.add(Conversation(
            id=conversation_id,
            organization_id="org_a",
            owner_user_id=owner,
            title="Private history",
            last_message_at=datetime.now(timezone.utc),
        ))
        session.add_all([
            ConversationMessage(
                id="msg_user", conversation_id=conversation_id, organization_id="org_a", owner_user_id=owner,
                sequence=1, role="user", content="What does the granted invoice say?", generation_status="completed",
            ),
            ConversationMessage(
                id="msg_answer", conversation_id=conversation_id, organization_id="org_a", owner_user_id=owner,
                sequence=2, role="assistant", content="It contains authorised explicit gamma.", generation_status="completed",
                model="offline", prompt_version="test", retrieval_query="granted invoice", rewrite_performed=False,
            ),
        ])
        session.flush()
        session.add(ConversationCitation(
            id="cite_answer", message_id="msg_answer", document_id="viewer-grant", chunk_id="viewer-grant:0",
            position=1, source_id_snapshot="viewer-grant:0", document_title_snapshot="Granted invoice",
            chunk_index_snapshot=0, quote="authorised explicit gamma",
        ))
    return conversation_id


def test_conversations_are_owner_only_even_for_same_org_administrator(seeded_workspace):
    service = ConversationService()
    created = service.create(context("member"), "Member private chat")
    assert service.get(context("member"), created["id"])["title"] == "Member private chat"
    with pytest.raises(HTTPException) as denied:
        service.get(context("admin", AppRole.ADMINISTRATOR), created["id"])
    assert denied.value.status_code == 404
    with pytest.raises(HTTPException):
        service.get(context("other_admin", AppRole.ADMINISTRATOR, "org_b"), created["id"])


def test_revoked_source_redacts_history_excludes_model_context_and_hides_citation(seeded_workspace):
    service = ConversationService()
    conversation_id = seed_conversation(seeded_workspace)
    viewer = context("viewer", AppRole.VIEWER)
    before = service.get(viewer, conversation_id)
    assert before["messages"][1]["redacted"] is False
    assert before["messages"][1]["citations"][0]["document_id"] == "viewer-grant"

    with seeded_workspace.begin() as session:
        session.execute(delete(DocumentAccessGrant).where(
            DocumentAccessGrant.document_id == "viewer-grant",
            DocumentAccessGrant.user_id == "viewer",
        ))

    after = service.get(viewer, conversation_id)
    assert after["messages"][1]["redacted"] is True
    assert after["messages"][1]["content"] == REDACTED_ANSWER
    assert after["messages"][1]["citations"] == []
    history = service._safe_history(viewer, conversation_id, 99)
    assert history == [{"role": "user", "content": "What does the granted invoice say?"}]
    with pytest.raises(HTTPException) as hidden:
        service.citation(viewer, conversation_id, "cite_answer")
    assert hidden.value.status_code == 404


def test_feedback_and_deletion_are_owner_scoped_and_audited(seeded_workspace):
    service = ConversationService()
    conversation_id = seed_conversation(seeded_workspace)
    viewer = context("viewer", AppRole.VIEWER)
    result = service.feedback(viewer, conversation_id, "msg_answer", "incorrect_citation", "Quote needs review")
    assert result == {"category": "incorrect_citation", "comment": "Quote needs review"}
    with pytest.raises(HTTPException):
        service.feedback(context("member"), conversation_id, "msg_answer", "helpful", None)
    service.delete(viewer, conversation_id)
    with pytest.raises(HTTPException):
        service.get(viewer, conversation_id)


def test_idempotency_returns_saved_answer_and_pending_generation_blocks_overlap(seeded_workspace):
    service = ConversationService()
    conversation_id = seed_conversation(seeded_workspace, owner="member")
    with seeded_workspace.begin() as session:
        user = session.get(ConversationMessage, "msg_user")
        user.idempotency_key = "idem-existing"
    duplicate = service.ask(context("member"), conversation_id, "ignored", 5, "idem-existing")
    assert duplicate["id"] == "msg_answer"

    with seeded_workspace.begin() as session:
        answer = session.get(ConversationMessage, "msg_answer")
        answer.generation_status = "pending"
    with pytest.raises(HTTPException) as conflict:
        service.ask(context("member"), conversation_id, "another", 5, "idem-new-key")
    assert conflict.value.status_code == 409


def test_analytics_keep_unknown_usage_unknown_and_are_organization_scoped(seeded_workspace):
    with seeded_workspace.begin() as session:
        session.add(AIExecution(
            id="exec_one", organization_id="org_a", user_id="admin", status="insufficient",
            prompt_version="test", rewrite_performed=False, stage_metrics={"retrieve": {"duration_ms": 12}},
            source_count=0, citation_count=0, duration_ms=50,
        ))
    data = AnalyticsService().get(context("admin", AppRole.ADMINISTRATOR))
    assert data["statuses"]["insufficient"] == 1
    assert data["tokens"]["total"] is None
    assert data["estimated_cost_usd"] is None
    assert data["unknown_cost_executions"] == 1
    assert data["accuracy_claimed"] is False
