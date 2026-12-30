"""Thin HTTP routes for the profile agent.

Business logic lives in app.services.agent_conversation (public chat) and
app.services.agent_admin (owner dashboard operations).
"""
from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.session import get_db
from app.schemas.agent_control import (
    AgentSettingsInput,
    AgentSettingsResponse,
    NotificationSettingsInput,
    NotificationSettingsResponse,
    ProviderInput,
    ProviderListResponse,
    ProviderResponse,
    RestoreRevisionResponse,
    RevisionListResponse,
    TestResultResponse,
)
from app.schemas.responses import (
    AgentLeadPageResponse,
    AgentLeadRecord,
    AgentMessageResponse,
    AgentPollResponse,
    AgentSessionResponse,
    AgentSessionsResponse,
    AgentTranscriptResponse,
    AgentTransitionResponse,
)
from app.services import agent_admin, agent_brain, agent_control, agent_conversation  # noqa: F401
from app.services.agent_common import enqueue_new_visitor as _enqueue_new_visitor
from app.services.agent_conversation import MessageCommand
from app.services.notifications import enqueue_owner

public_router = APIRouter(prefix="/public/agent", tags=["Profile Agent"])
admin_router = APIRouter(prefix="/admin/agent", tags=["Profile Agent Admin"],
                         dependencies=[Depends(get_current_admin)])


class SessionInput(BaseModel):
    language: str = Field(default="ar", max_length=5)


class MessageInput(BaseModel):
    session_token: str = Field(min_length=16, max_length=128)
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must not be empty")
        return value
    channel: str = Field(default="text", max_length=10)
    client_message_id: str | None = Field(default=None, min_length=1, max_length=128,
                                           pattern=r"^[A-Za-z0-9._:-]+$")


class LeadStatusInput(BaseModel):
    status: str = Field(max_length=30)


class OwnerReplyInput(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message must not be empty")
        return value


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@public_router.post("/session", response_model=AgentSessionResponse, response_model_exclude_unset=True)
def start_session(payload: SessionInput, request: Request, db: Session = Depends(get_db)):
    return agent_conversation.start_session(db, payload.language, _client_ip(request))


@public_router.post("/message", response_model=AgentMessageResponse, response_model_exclude_unset=True)
def send_message(payload: MessageInput, request: Request, db: Session = Depends(get_db)):
    command = MessageCommand(session_token=payload.session_token, content=payload.content,
                             channel=payload.channel,
                             client_message_id=payload.client_message_id)
    # Pass module-level callables so existing test monkeypatch points keep
    # intercepting notifications exactly as before the refactor.
    return agent_conversation.send_message(
        db, command, _client_ip(request),
        notify_new_visitor=_enqueue_new_visitor, notify_owner=enqueue_owner)


@public_router.get("/messages", response_model=AgentPollResponse, response_model_exclude_unset=True)
def poll_messages(after_id: int = 0, limit: int = Query(default=100, ge=1, le=200),
                  x_agent_session: str = Header(default="", alias="X-Agent-Session"),
                  db: Session = Depends(get_db)):
    return agent_conversation.poll_messages(db, x_agent_session, after_id, limit)


@admin_router.get("/leads", response_model=AgentLeadPageResponse, response_model_exclude_unset=True)
def list_leads(status: str | None = None, page: int = Query(1, ge=1, le=1000),
               page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return agent_admin.list_leads(db, status, page, page_size)


@admin_router.patch("/leads/{lead_id}", response_model=AgentLeadRecord, response_model_exclude_unset=True)
def update_lead(lead_id: int, payload: LeadStatusInput, db: Session = Depends(get_db)):
    return agent_admin.update_lead(db, lead_id, payload.status)


@admin_router.get("/sessions", response_model=AgentSessionsResponse, response_model_exclude_unset=True)
def list_sessions(page: int = Query(1, ge=1, le=1000),
                  page_size: int = Query(100, ge=1, le=100),
                  db: Session = Depends(get_db)):
    return agent_admin.list_sessions(db, page, page_size)


@admin_router.get("/sessions/{session_id}/messages", response_model=AgentTranscriptResponse, response_model_exclude_unset=True)
def session_messages(session_id: int, after_id: int = 0,
                     limit: int = Query(default=100, ge=1, le=200),
                     mark_read: bool = True,
                     db: Session = Depends(get_db)):
    return agent_admin.session_messages(db, session_id, after_id, limit, mark_read)


@admin_router.post("/sessions/{session_id}/takeover", response_model=AgentTransitionResponse, response_model_exclude_unset=True)
def takeover(session_id: int, db: Session = Depends(get_db)):
    return agent_admin.takeover(db, session_id)


@admin_router.post("/sessions/{session_id}/reply", response_model=AgentTransitionResponse, response_model_exclude_unset=True)
def owner_reply(session_id: int, payload: OwnerReplyInput, db: Session = Depends(get_db)):
    return agent_admin.owner_reply(db, session_id, payload.content)


@admin_router.post("/sessions/{session_id}/release", response_model=AgentTransitionResponse, response_model_exclude_unset=True)
def release(session_id: int, db: Session = Depends(get_db)):
    return agent_admin.release(db, session_id)


@admin_router.post("/sessions/{session_id}/close", response_model=AgentTransitionResponse, response_model_exclude_unset=True)
def close(session_id: int, db: Session = Depends(get_db)):
    return agent_admin.close(db, session_id)


# --- Agent control dashboard (settings / providers / notifications) ---

@admin_router.get("/control/settings", response_model=AgentSettingsResponse)
def get_control_settings(db: Session = Depends(get_db)):
    return agent_control.settings_response(agent_control.get_settings_row(db))


@admin_router.put("/control/settings", response_model=AgentSettingsResponse)
def put_control_settings(payload: AgentSettingsInput, db: Session = Depends(get_db)):
    return agent_control.update_settings(db, payload)


@admin_router.get("/control/providers", response_model=ProviderListResponse)
def get_providers(db: Session = Depends(get_db)):
    return agent_control.list_providers(db)


@admin_router.post("/control/providers", response_model=ProviderResponse)
def post_provider(payload: ProviderInput, db: Session = Depends(get_db)):
    return agent_control.create_provider(db, payload)


@admin_router.patch("/control/providers/{provider_id}", response_model=ProviderResponse)
def patch_provider(provider_id: int, payload: ProviderInput,
                   db: Session = Depends(get_db)):
    return agent_control.update_provider(db, provider_id, payload)


@admin_router.delete("/control/providers/{provider_id}", response_model=TestResultResponse)
def remove_provider(provider_id: int, db: Session = Depends(get_db)):
    return agent_control.delete_provider(db, provider_id)


@admin_router.post("/control/providers/{provider_id}/test",
                   response_model=TestResultResponse)
def test_provider(provider_id: int, db: Session = Depends(get_db)):
    return agent_control.test_provider(db, provider_id)


@admin_router.get("/control/notifications", response_model=NotificationSettingsResponse)
def get_notifications(db: Session = Depends(get_db)):
    return agent_control.notification_response(agent_control.get_notification_row(db))


@admin_router.put("/control/notifications", response_model=NotificationSettingsResponse)
def put_notifications(payload: NotificationSettingsInput, db: Session = Depends(get_db)):
    return agent_control.update_notifications(db, payload)


@admin_router.get("/control/revisions", response_model=RevisionListResponse)
def get_control_revisions(page: int = 1, page_size: int = 20,
                          db: Session = Depends(get_db)):
    return agent_control.list_revisions(db, page=page, page_size=page_size)


@admin_router.post("/control/revisions/{revision_id}/restore",
                   response_model=RestoreRevisionResponse)
def post_restore_revision(revision_id: int, db: Session = Depends(get_db)):
    return agent_control.restore_revision(db, revision_id)


@admin_router.post("/control/notifications/test", response_model=TestResultResponse)
def test_notifications(db: Session = Depends(get_db)):
    return agent_control.test_notifications(db)
