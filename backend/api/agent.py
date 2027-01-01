"""
VoxPilot - Agent API Endpoints
Provides RESTful FastAPI endpoints for triggering agent requests, monitoring execution state,
inspecting pending confirmations, approving/rejecting consequential actions, querying conversation history,
and listing registered tools.
"""

from __future__ import annotations

import functools
import logging
import threading
from typing import Dict, Any, Optional, List
from pathlib import Path
import anyio
from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator

from backend.agent.graph import VoxPilotAgent
from backend.agent.state import VoxPilotState
from backend.database.models import normalize_plan_steps
from backend.database.repository import DatabaseRepository
from backend.automation.confirmation_manager import (
    InvalidConfirmationError,
    ConfirmationExpiredError,
    ReplayedConfirmationError,
    ConfirmationRejectedError,
)
from backend.automation.emergency_stop import (
    get_shared_emergency_stop_manager,
    EmergencyStopActiveError,
    UnsafeResetError,
)
from backend.database.audit_export import get_shared_audit_exporter
from backend.voice.audio_recorder import AudioRecorderError
from backend.voice.hotkey import (
    ReservedShortcutError,
    ShortcutConflictError,
    ShortcutValidationError,
)
from backend.voice.voice_service import (
    get_shared_voice_service,
    list_available_piper_voices,
)
from backend.automation.application_discovery import get_shared_discovery_service
from backend.automation.application_launcher import (
    AmbiguousApplicationError,
    ApplicationLauncher,
    ApplicationLauncherError,
    ApplicationNotAllowedError,
    ApplicationNotFoundError,
)
from backend.agent.tool_registry import get_shared_tool_registry
from backend.automation.confirmation_manager import (
    ConfirmationError,
    get_shared_confirmation_manager,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])

# In-memory execution store and synchronization
_EXECUTIONS: Dict[str, Dict[str, Any]] = {}
_EXECUTIONS_LOCK = threading.Lock()
_SHARED_AGENT: Optional[VoxPilotAgent] = None


def get_agent() -> VoxPilotAgent:
    """Retrieve or initialize the active shared VoxPilotAgent instance."""
    global _SHARED_AGENT
    if _SHARED_AGENT is None:
        _SHARED_AGENT = VoxPilotAgent()
    return _SHARED_AGENT


def set_agent(agent: Optional[VoxPilotAgent]) -> None:
    """Inject or override the shared agent instance (e.g. for testing)."""
    global _SHARED_AGENT
    _SHARED_AGENT = agent


def save_execution(execution_id: str, state: Dict[str, Any]) -> None:
    """Store or update execution state in thread-safe memory."""
    with _EXECUTIONS_LOCK:
        _EXECUTIONS[execution_id] = dict(state)


def get_execution(execution_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve execution state by id in thread-safe manner."""
    with _EXECUTIONS_LOCK:
        res = _EXECUTIONS.get(execution_id)
        return dict(res) if res is not None else None


def clear_executions() -> None:
    """Clear in-memory execution store (for tests)."""
    with _EXECUTIONS_LOCK:
        _EXECUTIONS.clear()


# ==============================================================================
# Pydantic Schemas
# ==============================================================================

class ExecuteRequest(BaseModel):
    user_input: str = Field(..., min_length=1, description="Natural language request or command.")
    execution_id: Optional[str] = Field(None, description="Optional custom identifier for the execution.")
    conversation_id: Optional[str] = Field(None, description="Optional conversation session identifier.")
    profile_id: Optional[str] = Field(None, description="Optional target profile identifier (defaults to active profile).")
    capture_id: Optional[str] = Field(None, description="Optional ephemeral screen capture identifier for visual Q&A.")
    clear_capture_after_use: bool = Field(True, description="Whether to scrub temporary screenshot data after execution.")


class ConfirmationApprovalRequest(BaseModel):
    token: str = Field(..., min_length=1, description="Cryptographic confirmation token to approve.")


class ConfirmationRejectionRequest(BaseModel):
    token: str = Field(..., min_length=1, description="Cryptographic confirmation token to reject.")
    reason: Optional[str] = Field(None, description="Optional reason for rejecting the action.")


class EmergencyStopRequest(BaseModel):
    reason: Optional[str] = Field("Emergency stop triggered via API.", description="Reason for triggering emergency stop.")


class EmergencyStopResetRequest(BaseModel):
    force: bool = Field(False, description="Deprecated force reset flag; disallowed in favor of operator recovery.")


class EmergencyStopRecoveryRequest(BaseModel):
    operator_justification: str = Field(..., min_length=10, description="Justification explaining verified physical/system state.")
    confirmed_terminated_operations: List[str] = Field(default_factory=list, description="List of operation IDs verified terminated.")
    verification_evidence: Optional[Dict[str, Any]] = Field(default=None, description="Optional evidence such as checked PIDs or logs.")


class AuditExportRequest(BaseModel):
    format: str = Field("json", description="Export format: 'json' or 'csv'.")
    filename: Optional[str] = Field(None, description="Optional custom destination filename (name only, no paths).")
    execution_id: Optional[str] = Field(None, description="Optional execution ID filter.")
    conversation_id: Optional[str] = Field(None, description="Optional conversation ID filter.")
    status_filter: Optional[str] = Field(None, description="Optional status filter ('completed', 'failed', 'cancelled', 'rate_limited').")
    start_date: Optional[str] = Field(None, description="Optional start datetime filter (ISO format or YYYY-MM-DD).")
    end_date: Optional[str] = Field(None, description="Optional end datetime filter (ISO format or YYYY-MM-DD).")
    confirm_overwrite: bool = Field(False, description="Whether to overwrite existing export file if it exists.")


class AuditExportResponse(BaseModel):
    export_id: str
    filename: str
    file_path: str
    format: str
    record_count: int
    exported_at: str
    status: str


class EmergencyStopStatusResponse(BaseModel):
    is_active: bool
    trigger_reason: Optional[str] = None
    trigger_source: Optional[str] = None
    triggered_at: Optional[float] = None
    reset_at: Optional[float] = None
    active_operations_count: int = 0
    active_operations: List[Dict[str, Any]] = Field(default_factory=list)


class PendingConfirmationInfo(BaseModel):
    token: str
    action: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    description: Optional[str] = None
    execution_id: Optional[str] = None
    step_index: Optional[int] = None


class ExecutionStatusResponse(BaseModel):
    execution_id: str
    conversation_id: Optional[str] = None
    execution_status: str
    user_input: str
    intent: Optional[str] = None
    confidence: Optional[float] = None
    plan: List[Dict[str, Any]] = Field(default_factory=list)
    execution_results: List[Dict[str, Any]] = Field(default_factory=list)
    completed_steps: List[Dict[str, Any]] = Field(default_factory=list)
    failed_steps: List[Dict[str, Any]] = Field(default_factory=list)
    response: Optional[str] = None
    error: Optional[str] = None
    requires_confirmation: bool = False
    pending_confirmation: Optional[PendingConfirmationInfo] = None
    replan_count: int = 0
    replan_history: List[Dict[str, Any]] = Field(default_factory=list)

    @field_validator("plan", mode="before")
    @classmethod
    def _validate_plan_list(cls, v: Any) -> List[Dict[str, Any]]:
        return normalize_plan_steps(v)

    @field_validator("execution_results", "completed_steps", "failed_steps", "replan_history", mode="before")
    @classmethod
    def _validate_dict_lists(cls, v: Any) -> List[Dict[str, Any]]:
        if not v or not isinstance(v, (list, tuple)):
            return []
        out: List[Dict[str, Any]] = []
        for idx, item in enumerate(v):
            if isinstance(item, dict):
                out.append(item)
            elif item is not None:
                out.append({"step_index": idx, "message": str(item)})
        return out


class ConversationInfo(BaseModel):
    conversation_id: str
    title: Optional[str] = None
    summary: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ConversationDetailResponse(BaseModel):
    conversation_id: str
    title: Optional[str] = None
    summary: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    context_summary: Optional[str] = None
    execution_count: int = 0


class ToolInfo(BaseModel):
    name: str
    category: str
    description: str
    is_consequential: bool


# ==============================================================================
# Security Helpers (CSRF & Origin Verification)
# ==============================================================================

def _verify_trusted_request(request: Request, require_desktop_token: bool = True) -> None:
    """Verify that incoming requests originate from trusted local loopback
    origins and, when running under an active desktop shell, present the
    desktop session token in ``X-VoxPilot-Desktop-Token``.
    """
    import re
    import secrets
    from backend.desktop.shell import get_shared_desktop_controller

    origin = request.headers.get("origin")
    if origin:
        origin_clean = origin.lower().strip()
        allowed = bool(re.match(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", origin_clean))
        if not allowed:
            logger.warning(f"Blocked cross-origin confirmation attempt from untrusted origin: {origin}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Cross-origin requests from origin '{origin}' are forbidden.",
            )

    desktop_token = request.headers.get("x-voxpilot-desktop-token")
    controller = get_shared_desktop_controller()
    if controller is not None and getattr(controller, "require_session_token", True):
        if require_desktop_token:
            if not desktop_token or not secrets.compare_digest(desktop_token, controller.session_token):
                logger.warning("Blocked API request without valid desktop session token.")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Missing or invalid desktop session token.",
                )
        elif desktop_token and not secrets.compare_digest(desktop_token, controller.session_token):
            logger.warning("Blocked desktop focus request with invalid desktop session token.")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid desktop session token.",
            )


# ==============================================================================
# API Endpoints
# ==============================================================================

def _resolve_api_profile_id(agent: VoxPilotAgent, explicit_profile_id: Optional[str]) -> str:
    if explicit_profile_id and isinstance(explicit_profile_id, str) and explicit_profile_id.strip():
        return explicit_profile_id.strip()
    try:
        return agent.profile_service.get_active_profile_id()
    except Exception:
        return "default"


@router.post("/execute", response_model=ExecutionStatusResponse)
async def execute_request(request: ExecuteRequest, http_request: Request):
    """Execute a user natural language command through the LangGraph agent workflow."""
    _verify_trusted_request(http_request)
    if not request.user_input or not request.user_input.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User input cannot be empty or whitespace.",
        )

    agent = get_agent()
    try:
        final_state = await anyio.to_thread.run_sync(
            functools.partial(
                agent.process_request,
                user_input=request.user_input.strip(),
                execution_id=request.execution_id,
                conversation_id=request.conversation_id,
                profile_id=request.profile_id,
                capture_id=request.capture_id,
                clear_capture_after_use=request.clear_capture_after_use,
            )
        )
    except PermissionError as perm_err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(perm_err),
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(val_err),
        )
    except Exception as err:
        logger.error(f"Error processing agent execution: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent execution encountered an unhandled error: {err}",
        )

    exec_id = final_state.get("execution_id", "")
    save_execution(exec_id, final_state)

    if final_state.get("execution_status") == "rate_limited":
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=final_state.get("error") or "Rate limit or execution budget exceeded.",
        )

    return final_state


@router.get("/status/{execution_id}", response_model=ExecutionStatusResponse)
async def get_execution_status(
    execution_id: str,
    profile_id: Optional[str] = Query(None),
):
    """Fetch the current status and execution history for a specific execution ID."""
    agent = get_agent()
    target_profile = _resolve_api_profile_id(agent, profile_id)

    # Check in-memory store first (enforce profile ownership)
    state = get_execution(execution_id)
    if state:
        if (state.get("profile_id") or "default") != target_profile:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution session '{execution_id}' not found.",
            )
        return state

    # Query persistent SQLite database repository
    try:
        record = await agent.repository.get_execution(execution_id, profile_id=target_profile)
        if record:
            steps = await agent.repository.get_execution_steps(execution_id)
            completed_steps = [s.to_dict() for s in steps if s.execution_status == "completed"]
            failed_steps = [s.to_dict() for s in steps if s.execution_status == "failed"]
            return ExecutionStatusResponse(
                execution_id=record.execution_id,
                conversation_id=record.conversation_id,
                execution_status=record.execution_status,
                user_input=record.user_input,
                intent=record.intent,
                plan=record.get_plan(),
                execution_results=[s.to_dict() for s in steps],
                completed_steps=completed_steps,
                failed_steps=failed_steps,
                response=record.response,
                error=record.error,
                requires_confirmation=False,
                pending_confirmation=None,
            )
    except Exception as err:
        logger.warning(f"Error fetching execution {execution_id} from database: {err}")

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Execution session '{execution_id}' not found.",
    )


@router.get("/conversations", response_model=List[ConversationInfo])
async def list_conversations(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    profile_id: Optional[str] = Query(None),
):
    """List stored conversations ordered by most recent activity, scoped to profile."""
    agent = get_agent()
    target_profile = _resolve_api_profile_id(agent, profile_id)
    try:
        convs = await agent.repository.list_conversations(
            limit=limit,
            offset=offset,
            profile_id=target_profile,
        )
        return [
            ConversationInfo(
                conversation_id=c.conversation_id,
                title=c.title,
                summary=c.summary,
                created_at=c.created_at.isoformat() if c.created_at else None,
                updated_at=c.updated_at.isoformat() if c.updated_at else None,
            )
            for c in convs
        ]
    except Exception as err:
        logger.error(f"Error listing conversations: {err}", exc_info=True)
        return []


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation_details(
    conversation_id: str,
    profile_id: Optional[str] = Query(None),
):
    """Retrieve metadata, turn summary, and context for an isolated conversation."""
    agent = get_agent()
    target_profile = _resolve_api_profile_id(agent, profile_id)
    record = await agent.repository.get_conversation(conversation_id, profile_id=target_profile)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found.",
        )

    executions = await agent.repository.list_executions_for_conversation(
        conversation_id,
        profile_id=target_profile,
    )
    ctx = agent.context_manager.get_context(conversation_id)
    return ConversationDetailResponse(
        conversation_id=record.conversation_id,
        title=record.title,
        summary=record.summary,
        created_at=record.created_at.isoformat() if record.created_at else None,
        updated_at=record.updated_at.isoformat() if record.updated_at else None,
        context_summary=ctx.get_summary_text(),
        execution_count=len(executions),
    )


@router.get("/conversations/{conversation_id}/executions", response_model=List[ExecutionStatusResponse])
async def list_conversation_executions(
    conversation_id: str,
    profile_id: Optional[str] = Query(None),
):
    """Retrieve all execution records belonging to a conversation."""
    agent = get_agent()
    target_profile = _resolve_api_profile_id(agent, profile_id)
    record = await agent.repository.get_conversation(conversation_id, profile_id=target_profile)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found.",
        )

    records = await agent.repository.list_executions_for_conversation(
        conversation_id,
        profile_id=target_profile,
    )
    results = []
    for r in records:
        try:
            results.append(
                ExecutionStatusResponse(
                    execution_id=r.execution_id,
                    conversation_id=r.conversation_id,
                    execution_status=r.execution_status,
                    user_input=r.user_input,
                    intent=r.intent,
                    plan=r.get_plan(),
                    response=r.response,
                    error=r.error,
                    requires_confirmation=False,
                    pending_confirmation=None,
                )
            )
        except Exception as rec_err:
            logger.warning(
                "Recovered malformed execution record '%s' in conversation '%s': %s",
                getattr(r, "execution_id", "unknown"),
                conversation_id,
                rec_err,
            )
            results.append(
                ExecutionStatusResponse(
                    execution_id=str(getattr(r, "execution_id", "") or "unknown"),
                    conversation_id=str(getattr(r, "conversation_id", conversation_id) or conversation_id),
                    execution_status=str(getattr(r, "execution_status", "completed") or "completed"),
                    user_input=str(getattr(r, "user_input", "") or ""),
                    intent=getattr(r, "intent", None),
                    plan=[],
                    response=getattr(r, "response", None),
                    error=getattr(r, "error", None),
                    requires_confirmation=False,
                    pending_confirmation=None,
                )
            )
    return results


@router.get("/confirmations/{execution_id}", response_model=PendingConfirmationInfo)
def get_pending_confirmation(execution_id: str):
    """Retrieve details of the pending confirmation for an execution awaiting approval."""
    state = get_execution(execution_id)
    if not state:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution session '{execution_id}' not found.",
        )

    pending = state.get("pending_confirmation")
    if not pending or state.get("execution_status") != "confirmation_required":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No pending confirmation awaiting approval for execution '{execution_id}'.",
        )

    return pending


@router.post("/confirmations/{execution_id}/approve", response_model=ExecutionStatusResponse)
async def approve_confirmation(
    execution_id: str,
    request: ConfirmationApprovalRequest,
    http_request: Request,
):
    """Approve a pending confirmation token and resume agent execution."""
    _verify_trusted_request(http_request)

    state = get_execution(execution_id)
    if not state:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution session '{execution_id}' not found.",
        )

    if state.get("execution_status") != "confirmation_required":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Execution '{execution_id}' is not awaiting confirmation. Current status: '{state.get('execution_status')}'.",
        )

    pending = state.get("pending_confirmation")
    if not pending or pending.get("token") != request.token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Confirmation token does not match the pending action token for this execution.",
        )

    agent = get_agent()
    try:
        agent.confirmation_manager.approve_confirmation(request.token)
    except (InvalidConfirmationError, ConfirmationExpiredError, ReplayedConfirmationError, ConfirmationRejectedError) as conf_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to approve confirmation token: {conf_err}",
        )

    try:
        new_state = await anyio.to_thread.run_sync(
            functools.partial(agent.resume_execution, state, confirmation_token=request.token)
        )
    except Exception as res_err:
        logger.error(f"Failed resuming execution '{execution_id}': {res_err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed resuming execution: {res_err}",
        )

    save_execution(execution_id, new_state)
    return new_state


@router.post("/confirmations/{execution_id}/reject", response_model=ExecutionStatusResponse)
async def reject_confirmation(
    execution_id: str,
    request: ConfirmationRejectionRequest,
    http_request: Request,
):
    """Reject a pending confirmation token and cancel remaining execution."""
    _verify_trusted_request(http_request)

    state = get_execution(execution_id)
    if not state:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution session '{execution_id}' not found.",
        )

    if state.get("execution_status") != "confirmation_required":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Execution '{execution_id}' is not awaiting confirmation. Current status: '{state.get('execution_status')}'.",
        )

    pending = state.get("pending_confirmation")
    if not pending or pending.get("token") != request.token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Confirmation token does not match the pending action token for this execution.",
        )

    agent = get_agent()
    try:
        agent.confirmation_manager.reject_confirmation(request.token)
    except Exception as conf_err:
        logger.warning(f"Error marking token rejected in ConfirmationManager: {conf_err}")

    reason_str = request.reason or "Action was rejected by user."
    state["execution_status"] = "cancelled"
    state["pending_confirmation"] = None
    state["response"] = f"Execution cancelled by user: {reason_str}"
    save_execution(execution_id, state)
    try:
        agent.repository.save_execution_sync(state)
    except Exception as db_err:
        logger.warning(f"Error persisting cancelled execution to db: {db_err}")
    return state


@router.get("/tools", response_model=List[ToolInfo])
def list_available_tools():
    """List all registered tools available to the VoxPilot agent."""
    agent = get_agent()
    tools = agent.tool_registry.list_tool_definitions()
    return [
        ToolInfo(
            name=t.name,
            category=t.category,
            description=t.description,
            is_consequential=t.inherent_confirmation,
        )
        for t in tools
    ]


# ==============================================================================
# Emergency Stop Endpoints
# ==============================================================================

@router.post("/emergency-stop")
async def trigger_emergency_stop_endpoint(
    http_request: Request,
    req: Optional[EmergencyStopRequest] = None,
):
    """Trigger the global emergency stop immediately, halting all active operations."""
    _verify_trusted_request(http_request)
    reason = req.reason if req and req.reason else "Emergency stop triggered via API."
    manager = get_shared_emergency_stop_manager()
    status_info = manager.trigger_emergency_stop(reason=reason, source="api")
    return {
        "success": True,
        "message": "Global emergency stop triggered successfully.",
        **status_info,
    }


@router.get("/emergency-stop/status", response_model=EmergencyStopStatusResponse)
async def get_emergency_stop_status_endpoint():
    """Query current global emergency stop latch status and active operations."""
    manager = get_shared_emergency_stop_manager()
    return manager.get_emergency_stop_status()


@router.post("/emergency-stop/reset")
async def reset_emergency_stop_endpoint(
    http_request: Request,
    req: Optional[EmergencyStopResetRequest] = None,
):
    """Explicitly reset the global emergency stop after verifying safe state."""
    _verify_trusted_request(http_request)
    force = req.force if req else False
    manager = get_shared_emergency_stop_manager()
    try:
        status_info = manager.reset_emergency_stop(force=force)
        return {
            "success": True,
            "message": "Emergency stop successfully reset.",
            **status_info,
        }
    except UnsafeResetError as err:
        logger.warning(f"Unsafe emergency stop reset rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        )


@router.post("/emergency-stop/recover")
async def recover_emergency_stop_endpoint(
    http_request: Request,
    req: EmergencyStopRecoveryRequest,
):
    """Authorized operator endpoint to recover from emergency stop with verified evidence."""
    _verify_trusted_request(http_request)
    manager = get_shared_emergency_stop_manager()
    try:
        status_info = manager.operator_emergency_recovery(
            operator_justification=req.operator_justification,
            confirmed_terminated_operations=req.confirmed_terminated_operations,
            verification_evidence=req.verification_evidence,
        )
        return {
            "success": True,
            "message": "Emergency stop recovery completed successfully.",
            **status_info,
        }
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )
    except UnsafeResetError as err:
        logger.warning(f"Emergency stop recovery rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        )


# ==============================================================================
# Audit Export Endpoints (Localhost Only, CSRF Protected)
# ==============================================================================

@router.post("/audit/export", response_model=AuditExportResponse)
async def export_audit_trail_endpoint(
    http_request: Request,
    req: AuditExportRequest,
):
    """Securely export scrubbed audit records to JSON or CSV in the approved export directory."""
    _verify_trusted_request(http_request)
    exporter = get_shared_audit_exporter()

    filters: Dict[str, Any] = {}
    if req.execution_id:
        filters["execution_id"] = req.execution_id
    if req.conversation_id:
        filters["conversation_id"] = req.conversation_id
    if req.status_filter:
        filters["status"] = req.status_filter
    if req.start_date:
        filters["start_date"] = req.start_date
    if req.end_date:
        filters["end_date"] = req.end_date

    export_format = (req.format or "json").lower().strip()
    try:
        if export_format == "json":
            result = exporter.export_json(
                filename=req.filename,
                filters=filters,
                confirm_overwrite=req.confirm_overwrite,
            )
        elif export_format == "csv":
            result = exporter.export_csv(
                filename=req.filename,
                filters=filters,
                confirm_overwrite=req.confirm_overwrite,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported export format '{req.format}'. Supported formats: 'json', 'csv'.",
            )
        return AuditExportResponse(**result)
    except FileExistsError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )


@router.get("/audit/exports", response_model=List[AuditExportResponse])
async def list_audit_exports_endpoint(
    http_request: Request,
):
    """Retrieve metadata for all previously generated audit exports in the approved directory."""
    _verify_trusted_request(http_request)
    exporter = get_shared_audit_exporter()
    exports = exporter.list_exports()
    return [AuditExportResponse(**exp) for exp in exports]


@router.get("/audit/exports/{export_id}/status", response_model=AuditExportResponse)
async def get_audit_export_status_endpoint(
    http_request: Request,
    export_id: str,
):
    """Retrieve metadata and status for a previously generated audit export."""
    _verify_trusted_request(http_request)
    exporter = get_shared_audit_exporter()
    info = exporter.get_export_status(export_id)
    if not info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit export '{export_id}' not found.",
        )
    return AuditExportResponse(**info)


@router.get("/audit/exports/{export_id}/download")
async def download_audit_export_endpoint(
    http_request: Request,
    export_id: str,
):
    """Securely stream a generated audit export file to the user.

    Validates export ID, enforces destination containment within approved export dir,
    prevents path traversal, sets safe Content-Disposition headers, and never executes files.
    """
    _verify_trusted_request(http_request)

    if not export_id or "/" in export_id or "\\" in export_id or ".." in export_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid export identifier format.",
        )

    exporter = get_shared_audit_exporter()
    info = exporter.get_export_status(export_id)
    if not info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit export '{export_id}' not found.",
        )

    file_path = Path(info.get("file_path", "")).resolve()
    try:
        if not file_path.is_relative_to(exporter.export_dir) or not file_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Export file not found or unauthorized path.",
            )
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid export file path resolution.",
        )

    export_format = str(info.get("format", "json")).lower()
    media_type = "application/json" if export_format == "json" else "text/csv"
    filename = str(info.get("filename", f"{export_id}.{export_format}"))

    from fastapi.responses import FileResponse
    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type=media_type,
    )


# ==============================================================================
# Voice Mode & Customizable Global Shortcut Endpoints
# ==============================================================================

class VoiceStartRequest(BaseModel):
    conversation_id: Optional[str] = Field(None, description="Optional conversation session identifier.")


class VoiceStopRequest(BaseModel):
    reason: Optional[str] = Field("Stopped by user", description="Optional reason for stopping voice mode.")


class VoiceConfigUpdateRequest(BaseModel):
    shortcut_enabled: Optional[bool] = Field(None, description="Enable or disable global keyboard shortcut.")
    shortcut: Optional[str] = Field(None, description="Global keyboard shortcut string (e.g. 'Ctrl+Shift+V').")
    microphone_device: Optional[Any] = Field(None, description="Microphone device index, name substring, or None for default.")
    tts_enabled: Optional[bool] = Field(None, description="Enable or disable Piper text-to-speech playback.")
    piper_voice: Optional[str] = Field(None, description="Installed Piper ONNX voice model filename.")
    streaming_vad_enabled: Optional[bool] = Field(None, description="Enable or disable dynamic WebRTC streaming VAD.")
    wake_word_enabled: Optional[bool] = Field(None, description="Enable or disable optional openWakeWord activation.")
    wake_word_cooldown_seconds: Optional[float] = Field(None, ge=0.5, le=30.0, description="Cooldown seconds between wake-word activations.")
    floating_orb_enabled: Optional[bool] = Field(None, description="Enable or disable the global floating voice orb.")
    floating_orb_visible: Optional[bool] = Field(None, description="Show or hide the floating voice orb without stopping voice mode.")
    floating_orb_show_when_idle: Optional[bool] = Field(None, description="Keep the floating orb visible even when voice mode is idle.")
    floating_orb_corner: Optional[str] = Field(None, description="Preferred screen corner: top_left, top_right, bottom_left, bottom_right, or custom.")
    floating_orb_x: Optional[int] = Field(None, description="Optional custom X screen coordinate for the floating orb.")
    floating_orb_y: Optional[int] = Field(None, description="Optional custom Y screen coordinate for the floating orb.")
    floating_orb_animations: Optional[bool] = Field(None, description="Enable or disable floating orb animations.")
    floating_orb_snap_to_edge: Optional[bool] = Field(None, description="Snap floating orb to nearest screen edge after dragging.")
    floating_orb_opacity: Optional[float] = Field(None, ge=0.55, le=1.0, description="Floating orb window opacity (0.55 to 1.0).")
    floating_orb_default_mode: Optional[str] = Field(None, description="Preferred orb mode: 'compact' or 'expanded'.")
    floating_orb_dynamic_enabled: Optional[bool] = Field(None, description="Enable dynamic AI state glow/animations on the floating orb.")
    floating_orb_live_visualization: Optional[bool] = Field(None, description="Enable live RMS/FFT voice waveform visualization.")
    floating_orb_animation_intensity: Optional[str] = Field(None, description="Orb animation intensity: 'subtle', 'balanced', or 'expressive'.")
    floating_orb_respect_reduced_motion: Optional[bool] = Field(None, description="Respect operating system reduced-motion setting.")


class VoiceShortcutUpdateRequest(BaseModel):
    shortcut: str = Field(..., min_length=1, description="New global keyboard shortcut combination (e.g. 'Ctrl+Shift+V').")
    enabled: Optional[bool] = Field(None, description="Optional flag to enable or disable the shortcut simultaneously.")


class MicrophoneTestRequest(BaseModel):
    device: Optional[Any] = Field(None, description="Microphone device index, name, or None for currently selected device.")
    duration_seconds: float = Field(0.5, ge=0.1, le=2.0, description="Test sample duration in seconds.")


@router.get("/voice/status")
async def get_voice_status_endpoint(
    since_event_id: int = Query(0, ge=0, description="Return voice events with event_id greater than this value."),
):
    """Retrieve live voice mode state, component diagnostics, shortcut status, and recent voice events."""
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.get_status, since_event_id=since_event_id)
    )


@router.post("/voice/start")
async def start_voice_mode_endpoint(
    http_request: Request,
    req: Optional[VoiceStartRequest] = None,
):
    """Activate Voice Mode and start listening for spoken commands."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    conv_id = req.conversation_id if req else None
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.start_voice_mode, conversation_id=conv_id, source="ui")
    )


@router.post("/voice/stop")
async def stop_voice_mode_endpoint(
    http_request: Request,
    req: Optional[VoiceStopRequest] = None,
):
    """Immediately stop active Voice Mode, cancel recording/playback, and release microphone."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    reason = req.reason if req and req.reason else "Stopped by user"
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.stop_voice_mode, reason=reason)
    )


@router.post("/voice/toggle")
async def toggle_voice_mode_endpoint(
    http_request: Request,
    req: Optional[VoiceStartRequest] = None,
):
    """Toggle Voice Mode on or off."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    conv_id = req.conversation_id if req else None
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.toggle_voice_mode, conversation_id=conv_id, source="ui")
    )


@router.post("/voice/interrupt")
async def interrupt_voice_endpoint(http_request: Request):
    """Immediately interrupt active speech playback or voice recording."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.interrupt_voice, reason="Interrupted by user")
    )


@router.post("/voice/ptt/start")
async def start_push_to_talk_endpoint(
    http_request: Request,
    req: Optional[VoiceStartRequest] = None,
):
    """Start push-to-talk microphone recording."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    conv_id = req.conversation_id if req else None
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.start_push_to_talk, conversation_id=conv_id)
    )


@router.post("/voice/ptt/stop")
async def stop_push_to_talk_endpoint(http_request: Request):
    """Stop push-to-talk recording, transcribe locally, and execute agent."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(voice_service.stop_push_to_talk)


@router.get("/voice/config")
async def get_voice_config_endpoint():
    """Retrieve current persistent voice settings and shortcut registration status."""
    voice_service = get_shared_voice_service()
    return {
        "settings": voice_service.settings_manager.get_settings(),
        "shortcut_status": voice_service.hotkey_listener.get_status(),
    }


@router.post("/voice/config")
async def update_voice_config_endpoint(
    http_request: Request,
    req: VoiceConfigUpdateRequest,
):
    """Validate, apply, and persist updated voice settings."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    updates = req.model_dump(exclude_unset=True)
    try:
        return await anyio.to_thread.run_sync(
            functools.partial(voice_service.update_config, updates)
        )
    except ReservedShortcutError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    except (ShortcutValidationError, AudioRecorderError, ValueError) as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    except ShortcutConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        )


@router.post("/voice/shortcut")
async def update_voice_shortcut_endpoint(
    http_request: Request,
    req: VoiceShortcutUpdateRequest,
):
    """Validate, register on Windows, and persist a custom global Voice Mode keyboard shortcut."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    try:
        return await anyio.to_thread.run_sync(
            functools.partial(voice_service.update_shortcut, req.shortcut, enabled=req.enabled)
        )
    except ReservedShortcutError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    except ShortcutValidationError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    except ShortcutConflictError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        )


@router.get("/voice/microphones")
async def list_microphones_endpoint():
    """List available microphone input devices and currently selected microphone."""
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(voice_service.list_microphones)


@router.post("/voice/microphones/test")
async def test_microphone_endpoint(
    http_request: Request,
    req: Optional[MicrophoneTestRequest] = None,
):
    """Test microphone input capture and signal level without saving audio to disk."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    device = req.device if req else None
    duration = req.duration_seconds if req else 0.5
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.test_microphone, device=device, duration_seconds=duration)
    )


@router.get("/voice/voices")
async def list_piper_voices_endpoint():
    """List all installed Piper ONNX voice models."""
    return {
        "voices": list_available_piper_voices(),
    }


class OrbPanelRequest(BaseModel):
    expanded: bool = Field(..., description="Whether the compact floating orb status panel is expanded.")
    persist: bool = Field(True, description="Whether to persist the chosen compact/expanded preference.")


class OrbPositionRequest(BaseModel):
    corner: Optional[str] = Field(None, description="Screen corner (top_left, top_right, bottom_left, bottom_right, custom).")
    x: Optional[int] = Field(None, description="Optional custom X coordinate.")
    y: Optional[int] = Field(None, description="Optional custom Y coordinate.")


class OrbDragMoveRequest(BaseModel):
    x: int = Field(..., description="Target X coordinate in physical screen pixels.")
    y: int = Field(..., description="Target Y coordinate in physical screen pixels.")


class OrbDragEndRequest(BaseModel):
    x: Optional[int] = Field(None, description="Optional final X coordinate in physical screen pixels.")
    y: Optional[int] = Field(None, description="Optional final Y coordinate in physical screen pixels.")


@router.post("/voice/orb/show")
async def show_floating_orb_endpoint(http_request: Request):
    """Restore/show the floating voice orb without altering active voice mode."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.update_config, {"floating_orb_visible": True})
    )


@router.post("/voice/orb/hide")
async def hide_floating_orb_endpoint(http_request: Request):
    """Hide the floating voice orb without disabling or stopping voice mode."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.update_config, {"floating_orb_visible": False})
    )


@router.post("/voice/orb/panel")
async def set_floating_orb_panel_endpoint(
    http_request: Request,
    req: OrbPanelRequest,
):
    """Expand or collapse the compact floating orb status panel window."""
    _verify_trusted_request(http_request)
    from backend.desktop.shell import get_shared_desktop_controller

    voice_service = get_shared_voice_service()
    if req.persist:
        mode = "expanded" if req.expanded else "compact"
        await anyio.to_thread.run_sync(
            functools.partial(voice_service.update_config, {"floating_orb_default_mode": mode})
        )
    desktop = get_shared_desktop_controller()
    if desktop is not None:
        desktop.orb_controller.set_panel_expanded(
            req.expanded,
            voice_service.settings_manager.get_settings(),
        )
    return {"expanded": req.expanded, "mode": "expanded" if req.expanded else "compact"}


@router.post("/voice/orb/drag/start")
async def start_floating_orb_drag_endpoint(http_request: Request):
    """Begin native Win32 dragging anchored at the current cursor grab offset."""
    _verify_trusted_request(http_request)
    from backend.desktop.shell import get_shared_desktop_controller

    voice_service = get_shared_voice_service()
    desktop = get_shared_desktop_controller()
    if desktop is None:
        return {"dragging": False, "x": None, "y": None}
    return desktop.orb_controller.begin_drag(voice_service.settings_manager.get_settings())


@router.post("/voice/orb/drag/move")
async def move_floating_orb_drag_endpoint(
    http_request: Request,
    req: OrbDragMoveRequest,
):
    """Move the floating orb window during drag without stealing focus."""
    _verify_trusted_request(http_request)
    from backend.desktop.shell import get_shared_desktop_controller

    voice_service = get_shared_voice_service()
    desktop = get_shared_desktop_controller()
    if desktop is None:
        return {"x": req.x, "y": req.y, "monitor_index": 0, "recovered": False}
    return desktop.orb_controller.move_drag(req.x, req.y, voice_service.settings_manager.get_settings())


@router.post("/voice/orb/drag/end")
async def end_floating_orb_drag_endpoint(
    http_request: Request,
    req: Optional[OrbDragEndRequest] = None,
):
    """Finalize native drag, apply optional edge snapping, and persist position."""
    _verify_trusted_request(http_request)
    from backend.desktop.shell import get_shared_desktop_controller

    voice_service = get_shared_voice_service()
    desktop = get_shared_desktop_controller()
    body = req or OrbDragEndRequest()
    if desktop is not None:
        result = await anyio.to_thread.run_sync(
            functools.partial(
                desktop.orb_controller.end_drag,
                voice_service.settings_manager.get_settings(),
                body.x,
                body.y,
            )
        )
        await anyio.to_thread.run_sync(
            functools.partial(
                voice_service.update_config,
                {
                    "floating_orb_corner": "custom",
                    "floating_orb_x": int(result["x"]),
                    "floating_orb_y": int(result["y"]),
                },
            )
        )
        return result
    if body.x is not None and body.y is not None:
        await anyio.to_thread.run_sync(
            functools.partial(
                voice_service.update_config,
                {
                    "floating_orb_corner": "custom",
                    "floating_orb_x": int(body.x),
                    "floating_orb_y": int(body.y),
                },
            )
        )
        return {"x": int(body.x), "y": int(body.y), "corner": "custom", "snapped": False, "recovered": False, "monitor_index": 0}
    return {"x": None, "y": None, "corner": "custom", "snapped": False, "recovered": False, "monitor_index": 0}


@router.post("/voice/orb/reset-position")
async def reset_floating_orb_position_endpoint(http_request: Request):
    """Reset the floating orb to its default primary monitor bottom-right position."""
    _verify_trusted_request(http_request)
    from backend.desktop.shell import get_shared_desktop_controller

    voice_service = get_shared_voice_service()
    desktop = get_shared_desktop_controller()
    status_payload = await anyio.to_thread.run_sync(
        functools.partial(
            voice_service.update_config,
            {
                "floating_orb_corner": "bottom_right",
                "floating_orb_x": None,
                "floating_orb_y": None,
            },
        )
    )
    if desktop is not None:
        desktop.orb_controller.reset_position(voice_service.settings_manager.get_settings())
    return status_payload


@router.post("/voice/orb/position")
async def update_floating_orb_position_endpoint(
    http_request: Request,
    req: OrbPositionRequest,
):
    """Reposition the floating voice orb and persist the preference."""
    _verify_trusted_request(http_request)
    voice_service = get_shared_voice_service()
    updates: Dict[str, Any] = {}
    if req.corner is not None:
        updates["floating_orb_corner"] = req.corner
    if req.x is not None:
        updates["floating_orb_x"] = req.x
    if req.y is not None:
        updates["floating_orb_y"] = req.y
    return await anyio.to_thread.run_sync(
        functools.partial(voice_service.update_config, updates)
    )


# ==============================================================================
# Application Discovery, Indexing, and Direct Launching Endpoints
# ==============================================================================


class RefreshApplicationsRequest(BaseModel):
    """Request schema for refreshing the application discovery index."""
    include_store_apps: bool = Field(default=True)


class DirectLaunchApplicationRequest(BaseModel):
    """Request schema for launching a discovered application from the dashboard."""
    query: str = Field(..., min_length=1, max_length=120)
    confirmation_token: Optional[str] = Field(default=None)


@router.get("/applications")
async def list_discovered_applications_endpoint(
    query: Optional[str] = Query(default=None, max_length=120),
    source: Optional[str] = Query(default=None, max_length=60),
    limit: int = Query(default=250, ge=1, le=500),
):
    """List or search discovered Windows applications, Store apps, Settings pages, and utilities."""
    discovery_service = get_shared_discovery_service()
    items = await anyio.to_thread.run_sync(
        functools.partial(
            discovery_service.list_applications,
            search_query=query,
            source_filter=source,
            limit=limit,
        )
    )
    summary = discovery_service.get_index_summary()
    return {
        "applications": [item.to_dict() for item in items],
        "returned_count": len(items),
        "total_count": summary.get("total_count", len(items)),
        "by_source": summary.get("by_source", {}),
        "last_refreshed_at": summary.get("last_refreshed_at"),
        "errors": summary.get("errors", []),
    }


@router.post("/applications/refresh")
async def refresh_discovered_applications_endpoint(
    http_request: Request,
    req: Optional[RefreshApplicationsRequest] = None,
):
    """Rescan the Windows system and refresh the application discovery index."""
    _verify_trusted_request(http_request)
    include_store = req.include_store_apps if req is not None else True
    discovery_service = get_shared_discovery_service()
    items = await anyio.to_thread.run_sync(
        functools.partial(discovery_service.refresh_index, include_store_apps=include_store)
    )
    summary = discovery_service.get_index_summary()
    return {
        "status": "refreshed",
        "applications": [item.to_dict() for item in items[:250]],
        "returned_count": min(len(items), 250),
        "total_count": summary.get("total_count", len(items)),
        "by_source": summary.get("by_source", {}),
        "last_refreshed_at": summary.get("last_refreshed_at"),
        "errors": summary.get("errors", []),
        "message": f"Application index refreshed ({summary.get('total_count', len(items))} applications indexed).",
    }


@router.post("/applications/launch")
async def launch_discovered_application_endpoint(
    http_request: Request,
    req: DirectLaunchApplicationRequest,
):
    """Safely launch a discovered application, Store app, Settings page, or system utility."""
    _verify_trusted_request(http_request)

    estop = get_shared_emergency_stop_manager()
    if estop.is_emergency_stop_active():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot launch application while Emergency Stop is active ({estop.trigger_reason}).",
        )

    query = req.query.strip()
    registry = get_shared_tool_registry()
    conf_mgr = get_shared_confirmation_manager()
    params = {"application_name": query}

    requires_conf, action_type, conf_params = registry.check_confirmation_required(
        "launch_application", params
    )
    if requires_conf:
        if not req.confirmation_token:
            pending = conf_mgr.create_confirmation(
                action_type=action_type,
                action_params=conf_params,
                details={
                    "action": "launch_application",
                    "description": f"Launch sensitive system utility: {query}",
                    **conf_params,
                },
            )
            return {
                "success": False,
                "status": "confirmation_required",
                "requires_confirmation": True,
                "confirmation_token": pending.token,
                "display_name": query,
                "message": (
                    f"Launching '{query}' requires explicit confirmation. "
                    "Please approve the confirmation request to proceed."
                ),
            }
        try:
            conf_mgr.validate_and_consume(
                token=req.confirmation_token,
                action_type=action_type,
                action_params=conf_params,
            )
        except ConfirmationError as conf_err:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Confirmation verification failed: {conf_err}",
            )

    launcher = ApplicationLauncher()
    repo = DatabaseRepository()

    def _do_launch() -> Dict[str, Any]:
        return launcher.launch(query)

    try:
        result = await anyio.to_thread.run_sync(_do_launch)
        try:
            repo.log_action(
                execution_id=f"app_launch_{result.get('app_id', 'app')}",
                step_index=0,
                action_type="launch_application",
                parameters={
                    "application_name": query,
                    "resolved_app_id": result.get("app_id"),
                    "launch_method": result.get("launch_method"),
                    "source": result.get("source"),
                },
                status="completed",
                result_summary=result.get("message", f"Launched {result.get('display_name')}"),
            )
        except Exception as log_err:
            logger.debug("Audit log write warning during application launch: %s", log_err)
        return result

    except AmbiguousApplicationError as err:
        return {
            "success": False,
            "status": "ambiguous",
            "display_name": query,
            "candidates": list(err.candidates),
            "message": str(err),
        }
    except ApplicationNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        )
    except ApplicationNotAllowedError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(err),
        )
    except ApplicationLauncherError as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(err),
        )
