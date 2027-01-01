import time
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import verify_password, get_password_hash, create_access_token, revoke_token
from app.models.user import UserModel, UserRole
from app.schemas.auth import UserLogin, UserCreate, UserResponse, Token
from app.api.deps import get_current_user, oauth2_scheme, require_admin

router = APIRouter(prefix="/auth", tags=["Authentication"])

# In-memory sliding window rate limiter (10 attempts per minute per IP or account)
_login_attempts = defaultdict(list)
MAX_LOGIN_ATTEMPTS = 10
RATE_LIMIT_WINDOW = 60


def _check_rate_limit(key: str):
    now = time.time()
    attempts = [t for t in _login_attempts[key] if now - t < RATE_LIMIT_WINDOW]
    _login_attempts[key] = attempts
    if len(attempts) >= MAX_LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait 60 seconds before trying again."
        )


@router.post("/login", response_model=Token, summary="User login & JWT token retrieval")
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    from app.models.audit import AuditLogModel
    client_ip = request.client.host if request.client else "127.0.0.1"
    normalized_email = payload.email.strip().lower()
    account_key = f"acct:{normalized_email}"
    _check_rate_limit(client_ip)
    _check_rate_limit(account_key)

    user = db.query(UserModel).filter(UserModel.email == normalized_email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        now = time.time()
        _login_attempts[client_ip].append(now)
        _login_attempts[account_key].append(now)
        # Log security audit for failed attempt
        try:
            audit = AuditLogModel(
                user_id=user.user_id if user else None,
                action="USER_LOGIN_FAILED",
                entity_type="AUTH",
                entity_id=normalized_email,
                details={"reason": "Invalid credentials", "email": normalized_email, "severity": "SECURITY"},
                ip_address=client_ip
            )
            db.add(audit)
            db.commit()
        except Exception:
            db.rollback()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated. Contact hatchery administrator.")

    # Successful login: reset attempts
    _login_attempts.pop(client_ip, None)
    _login_attempts.pop(account_key, None)

    # Log successful login
    try:
        audit = AuditLogModel(
            user_id=user.user_id,
            action="USER_LOGIN_SUCCESS",
            entity_type="AUTH",
            entity_id=str(user.user_id),
            details={"email": user.email, "role": user.role.value, "severity": "INFO"},
            ip_address=client_ip
        )
        db.add(audit)
        db.commit()
    except Exception:
        db.rollback()

    token = create_access_token(subject=user.user_id, role=user.role.value)
    return Token(access_token=token, token_type="bearer", user=UserResponse.model_validate(user))


@router.get("/me", response_model=UserResponse, summary="Get current logged in user")
def get_me(current_user: UserModel = Depends(get_current_user)):
    return current_user


@router.post("/logout", summary="Revoke the active JWT session token")
def logout(
    request: Request,
    token: str = Depends(oauth2_scheme),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models.audit import AuditLogModel

    revoke_token(db, token)
    client_ip = request.client.host if request.client else "127.0.0.1"
    try:
        db.add(
            AuditLogModel(
                user_id=current_user.user_id,
                action="USER_LOGOUT",
                entity_type="AUTH",
                entity_id=str(current_user.user_id),
                details={"email": current_user.email, "severity": "INFO"},
                ip_address=client_ip,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
    return {"status": "success", "message": "Session terminated."}


@router.post("/register", response_model=UserResponse, summary="Admin creates a new user account")
def register_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    admin: UserModel = Depends(require_admin)
):
    clean_email = payload.email.strip().lower()
    existing = db.query(UserModel).filter(UserModel.email == clean_email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this email already exists.")

    new_user = UserModel(
        email=clean_email,
        hashed_password=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        must_change_password=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user
