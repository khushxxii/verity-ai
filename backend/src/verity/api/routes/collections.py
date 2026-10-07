from uuid import UUID

from fastapi import APIRouter

from verity.api import schemas
from verity.api.deps import Access, Db
from verity.repositories import collections as repository
from verity.services import collections

router = APIRouter(prefix="/collections", tags=["collections"])


@router.get("")
def list_collections(ctx: Access, db: Db) -> list[schemas.CollectionOut]:
    return [
        schemas.CollectionOut(
            id=collection.id,
            name=collection.name,
            visibility=collection.visibility,
            description=collection.description,
            document_count=count,
            can_write=can_write,
        )
        for collection, count, can_write in repository.list_readable(db, ctx)
    ]


@router.post("", status_code=201)
def create_collection(body: schemas.CollectionInput, ctx: Access, db: Db) -> schemas.CollectionRef:
    return schemas.CollectionRef.model_validate(
        collections.create(
            db, ctx, name=body.name, description=body.description, visibility=body.visibility
        )
    )


@router.patch("/{collection_id}")
def update_collection(
    collection_id: UUID, body: schemas.CollectionPatch, ctx: Access, db: Db
) -> schemas.CollectionRef:
    return schemas.CollectionRef.model_validate(
        collections.update(
            db,
            ctx,
            collection_id,
            name=body.name,
            description=body.description,
            visibility=body.visibility,
        )
    )


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: UUID, ctx: Access, db: Db) -> None:
    collections.remove(db, ctx, collection_id)


@router.get("/{collection_id}/grants")
def list_grants(collection_id: UUID, ctx: Access, db: Db) -> list[schemas.GrantOut]:
    return [
        schemas.GrantOut.model_validate(grant)
        for grant in collections.list_grants(db, ctx, collection_id)
    ]


@router.put("/{collection_id}/grants/{user_id}")
def set_grant(
    collection_id: UUID, user_id: UUID, body: schemas.GrantInput, ctx: Access, db: Db
) -> schemas.GrantOut:
    return schemas.GrantOut.model_validate(
        collections.set_grant(db, ctx, collection_id, user_id, body.access)
    )


@router.delete("/{collection_id}/grants/{user_id}", status_code=204)
def remove_grant(collection_id: UUID, user_id: UUID, ctx: Access, db: Db) -> None:
    collections.remove_grant(db, ctx, collection_id, user_id)
