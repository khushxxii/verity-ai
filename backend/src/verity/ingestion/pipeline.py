"""Turns a stored file into searchable passages.

`IngestionPipeline.run` is called by the background worker, and directly by tests and the
evaluation. The slow part, from reading to embedding, runs outside any database transaction.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from tempfile import SpooledTemporaryFile
from uuid import UUID, uuid5

from sqlalchemy import delete, insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from verity.config import ChunkingSettings
from verity.db.models import (
    Chunk,
    Document,
    DocumentSection,
    DocumentStatus,
    IngestionJob,
    JobStatus,
)
from verity.db.session import bind_tenant
from verity.embeddings.base import Embedder
from verity.ingestion.chunking import TextChunk, chunk_sections
from verity.ingestion.errors import IngestionError
from verity.ingestion.injection import looks_like_injection
from verity.ingestion.parsers import ParserLimits, Section, parse_document
from verity.ingestion.preprocess import preprocess
from verity.logs import get_logger
from verity.storage import FileStorage

logger = get_logger(__name__)

_INSERT_BATCH = 500


@dataclass(slots=True)
class _Prepared:
    sections: list[Section]
    chunks: list[TextChunk]
    vectors: list[list[float]]
    page_count: int | None
    author: str | None


def embedding_texts(title: str, chunks: list[TextChunk]) -> list[str]:
    """The title and heading give a short passage its subject. They are embedded with it but are
    not stored in the chunk, which stays an exact quote of the document.
    """
    return [f"{title}\n{chunk.heading or ''}\n{chunk.text}" for chunk in chunks]


class IngestionPipeline:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        storage: FileStorage,
        embedder: Embedder,
        chunking: ChunkingSettings,
        limits: ParserLimits,
    ):
        self._sessions = sessions
        self._storage = storage
        self._embedder = embedder
        self._chunking = chunking
        self._limits = limits

    def run(self, organisation_id: UUID, job_id: UUID) -> JobStatus:
        """Process one job. Raises on failures that are worth retrying."""
        claimed = self._claim(organisation_id, job_id)
        if claimed is None:
            logger.info("ingestion_skipped", job_id=str(job_id))
            return JobStatus.SUPERSEDED
        storage_key, file_type, title = claimed
        try:
            prepared = self._prepare(storage_key, file_type, title)
        except IngestionError as error:
            self.fail(organisation_id, job_id, error.code, error.message)
            return JobStatus.FAILED
        return self._store(organisation_id, job_id, prepared)

    def fail(self, organisation_id: UUID, job_id: UUID, code: str, message: str) -> None:
        def record(document: Document, job: IngestionJob, _session: Session) -> None:
            document.status = DocumentStatus.FAILED
            document.error_code = code
            document.error_message = message
            job.status = JobStatus.FAILED
            job.error_code = code
            job.finished_at = datetime.now(UTC)

        self._update(organisation_id, job_id, record)
        logger.warning("ingestion_failed", job_id=str(job_id), error_code=code)

    def _claim(self, organisation_id: UUID, job_id: UUID) -> tuple[str, str, str] | None:
        def start(document: Document, job: IngestionJob, _session: Session) -> None:
            document.status = DocumentStatus.PROCESSING
            document.error_code = document.error_message = None
            job.status = JobStatus.RUNNING
            job.attempts += 1
            job.started_at = datetime.now(UTC)

        document = self._update(organisation_id, job_id, start)
        return (document.storage_key, document.file_type, document.title) if document else None

    def _update(
        self,
        organisation_id: UUID,
        job_id: UUID,
        change: Callable[[Document, IngestionJob, Session], None],
    ) -> Document | None:
        """Apply a change if the job still owns the document.

        The row lock and the `current_job_id` check mean that a deleted document stays deleted and
        that a slow old job cannot overwrite the result of a newer one.
        """
        with self._sessions() as session:
            bind_tenant(session, organisation_id)
            job = session.get(IngestionJob, job_id)
            if job is None:
                return None
            document = session.get(Document, job.document_id, with_for_update=True)
            if document is None:
                return None
            if document.current_job_id != job.id or job.status is JobStatus.SUCCEEDED:
                if job.status is not JobStatus.SUCCEEDED:
                    job.status = JobStatus.SUPERSEDED
                    job.finished_at = datetime.now(UTC)
                session.commit()
                return None
            change(document, job, session)
            session.commit()
            return document

    def _prepare(self, storage_key: str, file_type: str, title: str) -> _Prepared:
        # Parsers need to seek, which an S3 response body cannot do.
        with SpooledTemporaryFile(max_size=8 * 1024 * 1024) as local:
            try:
                with self._storage.open(storage_key) as source:
                    while block := source.read(1024 * 1024):
                        local.write(block)
            except FileNotFoundError as error:
                raise IngestionError(
                    "file_missing", "The original file is missing. Delete the document and retry."
                ) from error
            local.seek(0)
            parsed = parse_document(local, file_type, self._limits)  # type: ignore[arg-type]

        sections = preprocess(parsed.sections)
        chunks = chunk_sections(sections, self._chunking)
        if not chunks:
            raise IngestionError("no_text", "The document does not contain any text to index.")
        vectors = self._embedder.embed(embedding_texts(title, chunks)).vectors
        return _Prepared(sections, chunks, vectors, parsed.page_count, parsed.author)

    def _store(self, organisation_id: UUID, job_id: UUID, prepared: _Prepared) -> JobStatus:
        def write(document: Document, job: IngestionJob, session: Session) -> None:
            rows = self._chunk_rows(document, prepared)
            session.execute(
                delete(DocumentSection).where(DocumentSection.document_id == document.id)
            )
            session.execute(
                delete(Chunk).where(
                    Chunk.document_id == document.id,
                    Chunk.id.not_in([row["id"] for row in rows]),
                )
            )
            session.execute(
                insert(DocumentSection),
                [
                    {
                        "organisation_id": document.organisation_id,
                        "document_id": document.id,
                        "position": position,
                        "page_number": section.page_number,
                        "heading": section.heading,
                        "content": section.text,
                    }
                    for position, section in enumerate(prepared.sections)
                ],
            )
            upsert = pg_insert(Chunk)
            upsert = upsert.on_conflict_do_update(
                index_elements=[Chunk.id],
                set_={
                    column: upsert.excluded[column]
                    for column in ("position", "injection_flag", "embedding_model", "embedding")
                },
            )
            for start in range(0, len(rows), _INSERT_BATCH):
                session.execute(upsert, rows[start : start + _INSERT_BATCH])

            now = datetime.now(UTC)
            document.status = DocumentStatus.INDEXED
            document.indexed_at = job.finished_at = now
            document.page_count = prepared.page_count
            document.author = prepared.author
            document.word_count = sum(len(section.text.split()) for section in prepared.sections)
            document.chunk_count = len(rows)
            document.flagged_chunk_count = sum(row["injection_flag"] for row in rows)
            job.status = JobStatus.SUCCEEDED

        document = self._update(organisation_id, job_id, write)
        if document is None:
            return JobStatus.SUPERSEDED
        logger.info(
            "ingestion_succeeded",
            job_id=str(job_id),
            document_id=str(document.id),
            chunks=document.chunk_count,
            flagged_chunks=document.flagged_chunk_count,
        )
        return JobStatus.SUCCEEDED

    def _chunk_rows(self, document: Document, prepared: _Prepared) -> list[dict]:
        return [
            {
                "id": uuid5(
                    document.id,
                    f"{chunk.section_position}:{chunk.char_start}:{chunk.char_end}:{chunk.text}",
                ),
                "organisation_id": document.organisation_id,
                "document_id": document.id,
                "position": position,
                "section_position": chunk.section_position,
                "char_start": chunk.char_start,
                "char_end": chunk.char_end,
                "page_number": chunk.page_number,
                "heading": chunk.heading,
                "content": chunk.text,
                "token_count": chunk.token_count,
                "injection_flag": looks_like_injection(chunk.text),
                "embedding_model": self._embedder.model_id,
                "embedding": vector,
            }
            for position, (chunk, vector) in enumerate(
                zip(prepared.chunks, prepared.vectors, strict=True)
            )
        ]
