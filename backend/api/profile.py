from fastapi import APIRouter, Depends
from models.user import User
from schemas.user import UserProfileResponse, PermissionRead
from auth.dependencies import get_current_user

router = APIRouter(tags=["User Profile"])

@router.get("/profile", response_model=UserProfileResponse)
def get_profile(current_user: User = Depends(get_current_user)):
    """Retrieve authenticated user basic profile context."""
    role_name = current_user.role.role_name if current_user.role else "Guest"
    org_name = current_user.organization.name if current_user.organization else ""
    
    return UserProfileResponse(
        id=current_user.id,
        full_name=current_user.full_name,
        email=current_user.email,
        role=role_name,
        organization=org_name, organization_id=current_user.organization_id,
        permissions=[PermissionRead(resource=item.resource, action=item.action) for item in (current_user.role.permissions if current_user.role else [])],
    )
