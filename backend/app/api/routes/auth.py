from fastapi import APIRouter, Request, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.schemas.auth import LoginRequest, LoginResponse, ProfileUpdate, UserOut
from app.security.tokens import create_access_token
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
async def login(
    body: LoginRequest, request: Request, response: Response, session: SessionDep
) -> LoginResponse:
    user = await auth_service.authenticate(
        session, body.email, body.password, getattr(request.state, "request_id", None)
    )
    token, expires_in = create_access_token(user.id, user.role)
    s = get_settings()
    response.set_cookie(
        s.cookie_name,
        token,
        max_age=expires_in,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )
    return LoginResponse(
        user=UserOut.model_validate(user), access_token=token, expires_in=expires_in
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> Response:
    # Stateless JWT: logout clears the cookie. Short expiry bounds the risk of a copied token;
    # a server-side denylist (jti) is a documented Phase 6 enhancement.
    s = get_settings()
    response.delete_cookie(s.cookie_name, path="/", httponly=True, secure=s.cookie_secure)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
async def update_me(body: ProfileUpdate, user: CurrentUser, session: SessionDep) -> UserOut:
    return UserOut.model_validate(await auth_service.update_profile(session, user, body))
