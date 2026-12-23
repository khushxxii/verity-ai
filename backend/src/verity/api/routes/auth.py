from fastapi import APIRouter, Depends, Request, Response

from verity.api import schemas
from verity.api.deps import Config, Db, Login, RedisClient, Storage, client_address
from verity.config import Settings
from verity.db.models import Role
from verity.repositories import identity
from verity.services import accounts, demo
from verity.services.rate_limit import check_rate_limit

router = APIRouter(prefix="/auth", tags=["authentication"])


def _set_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_absolute_ttl_hours * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def _limit_registration(request: Request, redis: RedisClient, settings: Config) -> None:
    check_rate_limit(
        redis, "register", client_address(request), settings.rate_limit_register_per_hour, 3600
    )


@router.post("/register", status_code=201, dependencies=[Depends(_limit_registration)])
def register(
    body: schemas.RegisterInput, response: Response, db: Db, settings: Config
) -> schemas.UserOut:
    login = accounts.register(
        db,
        settings,
        name=body.name,
        email=body.email,
        password=body.password,
        invitation_token=body.invitation_token,
    )
    _set_cookie(response, settings, login.token)
    return schemas.UserOut.model_validate(login.user)


@router.get("/options")
def options(settings: Config) -> schemas.AuthOptions:
    return schemas.AuthOptions(
        demo=settings.demo.enabled, registration=settings.registration_enabled
    )


@router.post("/demo", status_code=201)
def start_demo(
    request: Request,
    response: Response,
    db: Db,
    settings: Config,
    redis: RedisClient,
    storage: Storage,
) -> schemas.UserOut:
    """Create a guest with a private workspace. Only a public demo has this."""
    demo.check_new_guest(redis, settings.demo, client_address(request))
    login = demo.start(db, storage, settings)
    _set_cookie(response, settings, login.token)
    return schemas.UserOut.model_validate(login.user)


@router.post("/login")
def login(
    body: schemas.LoginInput,
    request: Request,
    response: Response,
    db: Db,
    settings: Config,
    redis: RedisClient,
) -> schemas.UserOut:
    limit = settings.rate_limit_login_per_minute
    # Counted per address and per account: one stops a single source trying many accounts, the
    # other stops many sources trying one account.
    check_rate_limit(redis, "login-address", client_address(request), limit * 3, 60)
    check_rate_limit(redis, "login-account", accounts.normalise_email(body.email), limit, 60)
    result = accounts.login(db, settings, email=body.email, password=body.password)
    _set_cookie(response, settings, result.token)
    return schemas.UserOut.model_validate(result.user)


@router.post("/logout", status_code=204)
def logout(login: Login, response: Response, db: Db, settings: Config) -> None:
    accounts.logout(db, login.session)
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.get("/me")
def me(login: Login, db: Db, settings: Config) -> schemas.MeOut:
    memberships = identity.memberships_of_user(db, login.user.id)
    current = next(
        (m for m in memberships if m.organisation_id == login.session.organisation_id), None
    )
    extractive = settings.llm_provider == "extractive"
    role: Role | None = current.role if current else None
    return schemas.MeOut(
        user=schemas.UserOut.model_validate(login.user),
        organisation=(
            schemas.OrganisationOut.model_validate(current.organisation) if current else None
        ),
        role=role,
        organisations=[
            schemas.MembershipOut(
                organisation=schemas.OrganisationOut.model_validate(m.organisation), role=m.role
            )
            for m in memberships
        ],
        assistant=schemas.AssistantInfo(
            provider=settings.llm_provider,
            model="sentence-quotes" if extractive else settings.llm_model,
            ready=extractive or settings.openai_api_key is not None,
        ),
        max_upload_bytes=settings.max_upload_bytes,
        demo=(
            schemas.DemoInfo(
                expires_at=demo.expires_at(login.user, settings.demo),
                uploads_per_day=settings.demo.uploads_per_day,
            )
            if settings.demo.enabled
            else None
        ),
    )


@router.post("/password", status_code=204)
def change_password(
    body: schemas.PasswordInput, login: Login, db: Db, settings: Config, redis: RedisClient
) -> None:
    check_rate_limit(
        redis, "password", str(login.user.id), settings.rate_limit_login_per_minute, 60
    )
    accounts.change_password(
        db, login.session, login.user, current=body.current_password, new=body.new_password
    )
