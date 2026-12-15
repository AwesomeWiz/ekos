from secrets import token_urlsafe
from typing import Optional
from sqlalchemy.orm import Session
from models.user import User
from auth.security import hash_password, verify_password, create_access_token

_DUMMY_PASSWORD_HASH = hash_password(token_urlsafe(32))

def authenticate_user(db: Session, email: str, password: str) -> Optional[User]:
    """Verify user credentials against PostgreSQL data."""
    user = db.query(User).filter(User.email == email).first()
    password_matches = verify_password(password, user.password_hash if user else _DUMMY_PASSWORD_HASH)
    if not user or not user.status or not password_matches:
        return None
    return user

def create_user_token(user: User) -> str:
    """Generate JWT containing user claims (id, role, organization)."""
    role_name = user.role.role_name if user.role else "Guest"
    org_name = user.organization.name if user.organization else ""
    
    payload = {
        "user_id": user.id,
        "sub": user.id,
        "email": user.email,
        "role": role_name,
        "organization": org_name
    }
    return create_access_token(payload)
