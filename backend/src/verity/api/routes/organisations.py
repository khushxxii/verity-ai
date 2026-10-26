from uuid import UUID

from fastapi import APIRouter, Request

from verity.api import schemas
from verity.api.deps import Access, Config, Db, Login, RedisClient, client_address
from verity.db.models import Membership
from verity.errors import PermissionDeniedError
from verity.services import accounts, organisations
from verity.services.rate_limit import check_rate_limit

router = APIRouter(tags=["organisations"])


@router.post("/organisations", status_code=201)
def create_organisation(
    body: schemas.OrganisationInput, login: Login, db: Db
) -> schemas.OrganisationOut:
    """Create an organisation, become its admin and switch to it."""
    return schemas.OrganisationOut.model_validate(
        accounts.create_organisation(db, login.session, login.user, name=body.name)
    )


@router.post("/organisations/{organisation_id}/switch", status_code=204)
def switch_organisation(organisation_id: UUID, login: Login, db: Db) -> None:
    accounts.switch_organisation(db, login.session, login.user, organisation_id)


@router.patch("/organisation")
def rename_organisation(
    body: schemas.OrganisationInput, ctx: Access, db: Db
) -> schemas.OrganisationOut:
    return schemas.OrganisationOut.model_validate(organisations.rename(db, ctx, body.name))


def _member(membership: Membership) -> schemas.MemberOut:
    return schemas.MemberOut(
        user=schemas.UserOut.model_validate(membership.user),
        role=membership.role,
        joined_at=membership.created_at,
    )


@router.get("/members")
def list_members(ctx: Access, db: Db) -> list[schemas.MemberOut]:
    return [_member(membership) for membership in organisations.list_members(db, ctx)]


@router.patch("/members/{user_id}")
def change_role(user_id: UUID, body: schemas.RoleInput, ctx: Access, db: Db) -> schemas.MemberOut:
    return _member(organisations.change_role(db, ctx, user_id, body.role))


@router.delete("/members/{user_id}", status_code=204)
def remove_member(user_id: UUID, ctx: Access, db: Db) -> None:
    organisations.remove_member(db, ctx, user_id)


@router.get("/invitations")
def list_invitations(ctx: Access, db: Db) -> list[schemas.InvitationOut]:
    return [
        schemas.InvitationOut.model_validate(invitation)
        for invitation in organisations.list_invitations(db, ctx)
    ]


@router.post("/invitations", status_code=201)
def invite(
    body: schemas.InvitationInput, ctx: Access, db: Db, settings: Config
) -> schemas.InvitationCreated:
    if settings.demo.enabled:
        # An invited account would outlive the workspace and could be used to share files.
        raise PermissionDeniedError("Invitations are switched off in the public demo.")
    invitation, token = organisations.invite(db, ctx, settings, email=body.email, role=body.role)
    return schemas.InvitationCreated(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
        link=f"{settings.public_origin}/invite/{token}",
    )


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: UUID, ctx: Access, db: Db) -> None:
    organisations.revoke_invitation(db, ctx, invitation_id)


# The token travels in the body so that it stays out of access logs.
@router.post("/invitations/preview")
def preview_invitation(
    body: schemas.TokenInput, request: Request, db: Db, redis: RedisClient
) -> schemas.InvitationPreview:
    check_rate_limit(redis, "invitation", client_address(request), 30, 60)
    invitation, has_account = accounts.preview_invitation(db, body.token)
    return schemas.InvitationPreview(
        organisation_name=invitation.organisation.name,
        email=invitation.email,
        role=invitation.role,
        has_account=has_account,
    )


@router.post("/invitations/accept", status_code=204)
def accept_invitation(body: schemas.TokenInput, login: Login, db: Db) -> None:
    accounts.accept_invitation(db, login.session, login.user, body.token)
