"""The public demo: guests with a private workspace that is deleted after a day.

Each guest is the admin of their own organisation, so the ordinary tenant isolation keeps visitors
apart. Nothing here weakens a check that applies to a normal installation.
"""

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from redis import Redis
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.auth.passwords import hash_password
from verity.auth.tokens import new_token
from verity.config import DemoSettings, Settings, get_settings
from verity.db.models import (
    Collection,
    CollectionVisibility,
    Document,
    Membership,
    Organisation,
    Role,
    User,
)
from verity.db.session import tenant_session
from verity.embeddings import get_embedder
from verity.embeddings.precomputed import RecordingEmbedder
from verity.errors import NotFoundError
from verity.ingestion.chunking import chunk_sections
from verity.ingestion.parsers import ParserLimits, parse_document
from verity.ingestion.pipeline import embedding_texts
from verity.ingestion.preprocess import preprocess
from verity.jobs.queue import warm_up_embedder
from verity.logs import get_logger
from verity.repositories import identity
from verity.services import accounts, collections, documents
from verity.services.accounts import Login
from verity.services.rate_limit import check_daily_allowance, check_rate_limit
from verity.storage import FileStorage

logger = get_logger(__name__)

# Reserved by RFC 2606 and refused by the registration form, so no real account can match.
GUEST_DOMAIN = "@demo.invalid"
_RESTRICTED = {"board-minutes-q1.md"}

# From the evaluation set. The last one has no answer in the documents, on purpose.
QUESTIONS = (
    "How do the rules for keeping unused leave differ between the UK and Germany?",
    "What is the current nightly hotel limit in the United Kingdom?",
    "Who has to sign off if I want to fly business class?",
    "What is the list price of the HX500 controller?",
)


def check_new_guest(redis: Redis, settings: DemoSettings, address: str) -> None:
    if not settings.enabled:
        raise NotFoundError("This installation has no public demo.")
    check_rate_limit(redis, "guest", address, settings.guests_per_address_per_hour, 3600)
    check_daily_allowance(
        redis,
        "guests",
        "all",
        settings.guests_per_day,
        "The demo has had all the visitors it can take today. It opens again at midnight UTC.",
    )


def check_question(redis: Redis, settings: DemoSettings, address: str) -> None:
    # The address first, so that someone who is already over their share uses up nothing else.
    check_daily_allowance(
        redis,
        "questions-address",
        address,
        settings.questions_per_address_per_day,
        "You have used today's questions for this demo. More are available after midnight UTC.",
    )
    check_daily_allowance(
        redis,
        "questions",
        "all",
        settings.questions_per_day,
        "This demo has answered all the questions it can today. More are available after "
        "midnight UTC. You can still browse the documents and earlier answers.",
    )


def check_upload(redis: Redis, settings: DemoSettings, user_id: UUID) -> None:
    check_daily_allowance(
        redis,
        "uploads",
        str(user_id),
        settings.uploads_per_day,
        f"The demo allows {settings.uploads_per_day} uploads or re-indexing runs a day.",
    )


def expires_at(user: User, settings: DemoSettings) -> datetime:
    return user.created_at + timedelta(hours=settings.lifetime_hours)


def start(db: Session, storage: FileStorage, settings: Settings) -> Login:
    """Create a guest, their workspace and its sample documents, which the worker then indexes."""
    user = User(
        email=f"guest-{uuid4().hex[:12]}{GUEST_DOMAIN}",
        name="Guest",
        password_hash=hash_password(new_token()),  # nobody knows it
    )
    db.add(user)
    db.flush()
    login = accounts.start_session(db, settings, user, None)
    organisation = accounts.create_organisation(db, login.session, user, name="Demo workspace")
    ctx = AccessContext(user.id, organisation.id, Role.ADMIN)
    general = db.scalars(select(Collection)).one()
    board = collections.create(
        db,
        ctx,
        name="Board",
        description="Only for named people.",
        visibility=CollectionVisibility.RESTRICTED,
    )
    for path in sample_documents(settings.demo.documents_path):
        with path.open("rb") as file:
            documents.upload(
                db,
                ctx,
                storage,
                settings,
                collection_id=board.id if path.name in _RESTRICTED else general.id,
                raw_filename=path.name,
                file=file,
            )
    warm_up_embedder()
    logger.info("demo_started", organisation_id=str(organisation.id))
    return login


def sample_documents(folder: Path) -> list[Path]:
    return sorted(path for path in folder.iterdir() if path.suffix in {".md", ".txt", ".pdf"})


def delete_expired(storage: FileStorage, settings: DemoSettings) -> int:
    """Delete guests past their lifetime with everything they own. Returns how many."""
    if not settings.enabled:
        return 0
    cutoff = datetime.now(UTC) - timedelta(hours=settings.lifetime_hours)
    with tenant_session() as db:
        guests = db.scalars(
            select(User.id).where(User.email.endswith(GUEST_DOMAIN), User.created_at < cutoff)
        ).all()
        owned = {
            guest: [m.organisation_id for m in identity.memberships_of_user(db, guest)]
            for guest in guests
        }
    for guest, organisation_ids in owned.items():
        for organisation_id in organisation_ids:
            _delete_workspace(storage, organisation_id)
        with tenant_session() as db:
            db.execute(delete(User).where(User.id == guest))
            db.commit()
    if owned:
        logger.info("demo_guests_deleted", count=len(owned))
    return len(owned)


def _delete_workspace(storage: FileStorage, organisation_id: UUID) -> None:
    with tenant_session(organisation_id) as db:
        emails = db.scalars(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.organisation_id == organisation_id)
        )
        if not all(email.endswith(GUEST_DOMAIN) for email in emails):
            logger.error("demo_workspace_has_members", organisation_id=str(organisation_id))
            return
        keys = db.scalars(
            select(Document.storage_key).where(Document.organisation_id == organisation_id)
        ).all()
        # Documents first: a collection cannot be deleted while it holds any.
        db.execute(delete(Document).where(Document.organisation_id == organisation_id))
        db.execute(delete(Organisation).where(Organisation.id == organisation_id))
        db.commit()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.exception("stored_file_not_deleted", storage_key=key)


def write_vectors(settings: Settings, target: Path) -> None:
    """Embed the sample documents exactly as ingestion would, and store the vectors."""
    recorder = RecordingEmbedder(get_embedder())
    limits = ParserLimits(settings.max_document_pages, settings.max_document_characters)
    for path in sample_documents(settings.demo.documents_path):
        with path.open("rb") as file:
            parsed = parse_document(file, path.suffix.removeprefix("."), limits)
        chunks = chunk_sections(preprocess(parsed.sections), settings.chunking)
        recorder.embed(embedding_texts(documents.title_from(path.name), chunks))
    recorder.save(target)


if __name__ == "__main__":
    write_vectors(get_settings(), Path(sys.argv[1]))
