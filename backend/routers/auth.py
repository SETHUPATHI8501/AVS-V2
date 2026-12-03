import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import AuthSession, AuthUser
from schemas import (
    AuthUserRead,
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    UserCreateRequest,
    UserPasswordResetRequest,
    UserUpdateRequest,
)
from services.auth import (
    SESSION_DURATION,
    get_current_session,
    get_current_user,
    hash_password,
    require_roles,
    token_digest,
    verify_password,
)
from services.governance_service import record_audit_event

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    username = payload.username.strip().casefold()
    user = db.query(AuthUser).filter(AuthUser.username == username).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username or password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + SESSION_DURATION
    db.add(
        AuthSession(
            token_hash=token_digest(token),
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    record_audit_event(
        db=db,
        actor=user.username,
        action="AUTHENTICATION_SUCCEEDED",
        target_type="AuthUser",
        target_id=str(user.id),
        details={"role": user.role},
    )
    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_at=expires_at,
        user=AuthUserRead.model_validate(user),
    )


@router.get("/me", response_model=AuthUserRead)
def get_me(user: AuthUser = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    auth_session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    auth_session.revoked_at = datetime.now(timezone.utc)
    db.commit()


@router.post("/password", response_model=AuthUserRead)
def change_password(
    payload: PasswordChangeRequest,
    user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose a new password different from the current password.",
        )

    user.password_hash = hash_password(payload.new_password)
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id,
        AuthSession.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    record_audit_event(
        db=db,
        actor=user.username,
        action="PASSWORD_CHANGED",
        target_type="AuthUser",
        target_id=str(user.id),
        details={},
    )
    return user


@router.get("/users", response_model=list[AuthUserRead])
def list_users(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin")),
):
    return db.query(AuthUser).order_by(AuthUser.username.asc()).all()


@router.post("/users", response_model=AuthUserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
    admin: AuthUser = Depends(require_roles("admin")),
):
    username = payload.username.strip().casefold()
    if db.query(AuthUser.id).filter(AuthUser.username == username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That username already exists.")

    user = AuthUser(
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit_event(
        db=db,
        actor=admin.username,
        action="AUTH_USER_CREATED",
        target_type="AuthUser",
        target_id=str(user.id),
        details={"role": user.role},
    )
    return user


@router.patch("/users/{user_id}", response_model=AuthUserRead)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
    admin: AuthUser = Depends(require_roles("admin")),
):
    user = db.query(AuthUser).filter(AuthUser.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if payload.role is None and payload.is_active is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide a role or active-state change.")

    next_role = payload.role or user.role
    next_active = user.is_active if payload.is_active is None else payload.is_active
    if user.role == "admin" and user.is_active and (next_role != "admin" or not next_active):
        remaining_admins = (
            db.query(AuthUser.id)
            .filter(
                AuthUser.role == "admin",
                AuthUser.is_active.is_(True),
                AuthUser.id != user.id,
            )
            .count()
        )
        if remaining_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one active administrator must remain.",
            )

    user.role = next_role
    user.is_active = next_active
    if not user.is_active:
        db.query(AuthSession).filter(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    db.refresh(user)
    record_audit_event(
        db=db,
        actor=admin.username,
        action="AUTH_USER_UPDATED",
        target_type="AuthUser",
        target_id=str(user.id),
        details={"role": user.role, "is_active": user.is_active},
    )
    return user


@router.post("/users/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_user_password(
    user_id: int,
    payload: UserPasswordResetRequest,
    db: Session = Depends(get_db),
    admin: AuthUser = Depends(require_roles("admin")),
):
    user = db.query(AuthUser).filter(AuthUser.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.password_hash = hash_password(payload.password)
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id,
        AuthSession.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    record_audit_event(
        db=db,
        actor=admin.username,
        action="AUTH_USER_PASSWORD_RESET",
        target_type="AuthUser",
        target_id=str(user.id),
        details={},
    )
