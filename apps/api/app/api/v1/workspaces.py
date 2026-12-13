"""Workspaces, membership, folders and activity logs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceAccess, client_ip, get_current_user, get_workspace_access
from app.core.database import get_db
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.models.document import Document
from app.models.enums import DocumentStatus, WorkspaceRole
from app.models.user import User
from app.models.workspace import Folder, Workspace, WorkspaceActivity, WorkspaceMember
from app.schemas.common import MessageResponse
from app.schemas.workspace import (
    ActivityOut,
    FolderCreate,
    FolderOut,
    MemberInvite,
    MemberOut,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceUpdate,
)
from app.services.ingestion import cleanup_document_resources
from app.services.storage import get_storage
from app.services.quotas import quota_mutation
from app.services.usage import log_audit
from app.rag.vector_store import get_vector_store

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


async def _workspace_out(session: AsyncSession, workspace: Workspace, role: str) -> WorkspaceOut:
    member_count = int(
        (
            await session.execute(
                select(func.count(WorkspaceMember.id)).where(
                    WorkspaceMember.workspace_id == workspace.id
                )
            )
        ).scalar_one()
    )
    document_count = int(
        (
            await session.execute(
                select(func.count(Document.id)).where(Document.workspace_id == workspace.id)
            )
        ).scalar_one()
    )
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        description=workspace.description,
        owner_id=workspace.owner_id,
        is_personal=workspace.is_personal,
        role=role,
        member_count=member_count,
        document_count=document_count,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


async def _record_activity(
    session: AsyncSession, workspace_id: uuid.UUID, actor_id: uuid.UUID | None, action: str, detail: str = ""
) -> None:
    session.add(
        WorkspaceActivity(
            workspace_id=workspace_id, actor_id=actor_id, action=action, detail=detail[:500]
        )
    )
    await session.commit()


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[WorkspaceOut]:
    membership = (
        await session.execute(
            select(WorkspaceMember.workspace_id, WorkspaceMember.role).where(
                WorkspaceMember.user_id == user.id
            )
        )
    ).all()
    roles = {workspace_id: role for workspace_id, role in membership}
    rows = (
        await session.execute(
            select(Workspace)
            .where(
                (Workspace.owner_id == user.id)
                | (Workspace.id.in_(list(roles.keys())) if roles else False)
            )
            .order_by(Workspace.is_personal.desc(), Workspace.created_at.asc())
        )
    ).scalars().all()
    output: list[WorkspaceOut] = []
    for workspace in rows:
        output.append(await _workspace_out(session, workspace, roles.get(workspace.id, WorkspaceRole.OWNER.value)))
    return output


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    workspace = Workspace(
        name=payload.name, description=payload.description, owner_id=user.id, is_personal=False
    )
    session.add(workspace)
    await session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id,
            role=WorkspaceRole.OWNER.value,
            invited_by=user.id,
        )
    )
    await session.commit()
    await session.refresh(workspace)
    await _record_activity(session, workspace.id, user.id, "workspace.create", workspace.name)
    await log_audit(
        session,
        action="workspace.create",
        actor_id=user.id,
        workspace_id=workspace.id,
        target_type="workspace",
        target_id=str(workspace.id),
        ip_address=client_ip(request),
    )
    return await _workspace_out(session, workspace, WorkspaceRole.OWNER.value)


@router.get("/{workspace_id}", response_model=WorkspaceOut)
async def get_workspace(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    access = await get_workspace_access(session, user, workspace_id)
    return await _workspace_out(session, access.workspace, access.role)


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
async def update_workspace(
    workspace_id: uuid.UUID,
    payload: WorkspaceUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    access = await get_workspace_access(session, user, workspace_id, minimum_role=WorkspaceRole.EDITOR.value)
    if payload.name is not None:
        access.workspace.name = payload.name.strip()
    if payload.description is not None:
        access.workspace.description = payload.description
    await session.commit()
    await _record_activity(session, workspace_id, user.id, "workspace.update", access.workspace.name)
    return await _workspace_out(session, access.workspace, access.role)


@router.delete("/{workspace_id}", response_model=MessageResponse)
async def delete_workspace(
    workspace_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    async with quota_mutation(session):
        access = await get_workspace_access(session, user, workspace_id)
        if not access.is_owner:
            raise ForbiddenError("Only the workspace owner can delete it.")
        if access.workspace.is_personal:
            raise ValidationError("The personal workspace cannot be deleted.")

        documents = (
            await session.execute(select(Document).where(Document.workspace_id == workspace_id))
        ).scalars().all()
        if any(doc.status == DocumentStatus.UPLOADING.value for doc in documents):
            raise ConflictError("A document is still uploading. Try again shortly.", code="upload_in_progress")
        storage = get_storage()
        for document in documents:
            cleanup = await cleanup_document_resources(document.id, workspace_id, document.storage_key)
            if not (cleanup["vectors"] and cleanup["storage"]):
                raise ConflictError("Workspace cleanup could not finish. Please retry deletion.", code="workspace_cleanup_failed")
        await get_vector_store().delete_workspace(workspace_id)
        await session.delete(access.workspace)
        await session.commit()
    try:
        # Remove any leftover local directory (best-effort).
        storage_root = getattr(storage, "root", None)
        if storage_root:
            import shutil

            shutil.rmtree(storage_root / "workspaces" / str(workspace_id), ignore_errors=True)
    except Exception:
        pass
    await log_audit(
        session,
        action="workspace.delete",
        actor_id=user.id,
        workspace_id=workspace_id,
        target_type="workspace",
        target_id=str(workspace_id),
        ip_address=client_ip(request),
        detail={"documents": len(documents)},
    )
    return MessageResponse(message="Workspace deleted with all documents and vectors.")


# --- Members ----------------------------------------------------------------


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
async def list_members(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[MemberOut]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(
            select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [
        MemberOut(
            id=member.id,
            user_id=member.user_id,
            email=account.email,
            full_name=account.full_name,
            role=member.role,
            created_at=member.created_at,
        )
        for member, account in rows
    ]


@router.post("/{workspace_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def invite_member(
    workspace_id: uuid.UUID,
    payload: MemberInvite,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MemberOut:
    access = await get_workspace_access(session, user, workspace_id)
    if not access.is_owner:
        raise ForbiddenError("Only the workspace owner can invite members.")
    email = payload.email.strip().lower()
    account = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if account is None:
        raise NotFoundError("No DocMind account uses that email. Ask them to register first.")
    if account.id == user.id:
        raise ConflictError("You are already a member of this workspace.")
    existing = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == account.id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise ConflictError("That user is already a member.")
    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=account.id,
        role=payload.role,
        invited_by=user.id,
    )
    session.add(member)
    await session.commit()
    await session.refresh(member)
    await _record_activity(session, workspace_id, user.id, "member.invite", f"{email} as {payload.role}")
    await log_audit(
        session,
        action="workspace.member_invite",
        actor_id=user.id,
        workspace_id=workspace_id,
        target_type="user",
        target_id=str(account.id),
        detail={"role": payload.role},
    )
    return MemberOut(
        id=member.id,
        user_id=member.user_id,
        email=account.email,
        full_name=account.full_name,
        role=member.role,
        created_at=member.created_at,
    )


@router.patch("/{workspace_id}/members/{member_id}", response_model=MemberOut)
async def update_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: MemberUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MemberOut:
    access = await get_workspace_access(session, user, workspace_id)
    if not access.is_owner:
        raise ForbiddenError("Only the workspace owner can change roles.")
    member = await session.get(WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id:
        raise NotFoundError("Member not found.")
    if member.role == WorkspaceRole.OWNER.value:
        raise ForbiddenError("The owner role cannot be changed.")
    member.role = payload.role
    await session.commit()
    account = await session.get(User, member.user_id)
    await _record_activity(session, workspace_id, user.id, "member.role_update", f"{payload.role}")
    return MemberOut(
        id=member.id,
        user_id=member.user_id,
        email=account.email if account else "",
        full_name=account.full_name if account else "",
        role=member.role,
        created_at=member.created_at,
    )


@router.delete("/{workspace_id}/members/{member_id}", response_model=MessageResponse)
async def remove_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    access = await get_workspace_access(session, user, workspace_id)
    member = await session.get(WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id:
        raise NotFoundError("Member not found.")
    if member.role == WorkspaceRole.OWNER.value:
        raise ForbiddenError("The workspace owner cannot be removed.")
    if member.user_id != user.id and not access.is_owner:
        raise ForbiddenError("Only the owner can remove other members.")
    await session.delete(member)
    await session.commit()
    await _record_activity(session, workspace_id, user.id, "member.remove", str(member.user_id))
    return MessageResponse(message="Member removed.")


# --- Folders ----------------------------------------------------------------


@router.get("/{workspace_id}/folders", response_model=list[FolderOut])
async def list_folders(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[FolderOut]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(
            select(Folder).where(Folder.workspace_id == workspace_id).order_by(Folder.name)
        )
    ).scalars().all()
    return [FolderOut.model_validate(row) for row in rows]


@router.post("/{workspace_id}/folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
async def create_folder(
    workspace_id: uuid.UUID,
    payload: FolderCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> FolderOut:
    await get_workspace_access(session, user, workspace_id, minimum_role=WorkspaceRole.EDITOR.value)
    if payload.parent_id is not None:
        parent = await session.get(Folder, payload.parent_id)
        if parent is None or parent.workspace_id != workspace_id:
            raise NotFoundError("Parent folder not found in this workspace.")
    folder = Folder(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        parent_id=payload.parent_id,
        created_by=user.id,
    )
    session.add(folder)
    await session.commit()
    await session.refresh(folder)
    await _record_activity(session, workspace_id, user.id, "folder.create", folder.name)
    return FolderOut.model_validate(folder)


@router.delete("/{workspace_id}/folders/{folder_id}", response_model=MessageResponse)
async def delete_folder(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await get_workspace_access(session, user, workspace_id, minimum_role=WorkspaceRole.EDITOR.value)
    folder = await session.get(Folder, folder_id)
    if folder is None or folder.workspace_id != workspace_id:
        raise NotFoundError("Folder not found.")
    name = folder.name
    await session.delete(folder)
    await session.commit()
    await _record_activity(session, workspace_id, user.id, "folder.delete", name)
    return MessageResponse(message="Folder deleted. Documents were moved to the library root.")


# --- Activity ---------------------------------------------------------------


@router.get("/{workspace_id}/activity", response_model=list[ActivityOut])
async def list_activity(
    workspace_id: uuid.UUID,
    limit: int = 50,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ActivityOut]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(
            select(WorkspaceActivity)
            .where(WorkspaceActivity.workspace_id == workspace_id)
            .order_by(WorkspaceActivity.created_at.desc())
            .limit(max(1, min(limit, 200)))
        )
    ).scalars().all()
    return [ActivityOut.model_validate(row) for row in rows]
