"""Unit tests for repositories, domain exceptions, DI, and Pydantic schemas."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.database import (
    create_db_engine,
    create_session_factory,
    get_db,
    reset_default_engine,
)
from app.db.dependencies import get_segment_repository, get_session_repository
from app.models import (
    Base,
    MeetingSession,
    SegmentStatus,
    SessionStatus,
    TranscriptSegment,
)
from app.repositories import (
    SegmentNotFoundError,
    SegmentRepository,
    SegmentValidationError,
    SessionClosedError,
    SessionNotFoundError,
    SessionRepository,
)
from app.schemas import (
    SegmentCreateRequest,
    SegmentResponse,
    SegmentStatusUpdateRequest,
    SessionCreateRequest,
    SessionResponse,
    TranscriptResponse,
)


@pytest.fixture()
def mem_engine() -> Iterator[Engine]:
    """Create an isolated in-memory SQLite engine with all tables created."""
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def mem_session_factory(mem_engine: Engine):
    """Return a session factory bound to the in-memory SQLite engine."""
    return create_session_factory(mem_engine)


@pytest.fixture()
def mem_db(mem_session_factory) -> Iterator[Session]:
    """Provide a scoped SQLAlchemy Session backed by in-memory SQLite."""
    db = mem_session_factory()
    try:
        yield db
    finally:
        db.close()


def test_create_and_get_session_happy_path(mem_db: Session) -> None:
    """create_session generates a UUIDv4 ID and get_session retrieves it."""
    repo = SessionRepository(mem_db)
    created = repo.create_session(source_language=" en ", target_language=" tr ")

    parsed = uuid.UUID(created.id)
    assert parsed.version == 4
    assert created.source_language == "en"
    assert created.target_language == "tr"
    assert created.status == SessionStatus.CREATED
    assert created.ended_at is None

    fetched = repo.get_session(created.id)
    assert fetched.id == created.id
    assert fetched.status == SessionStatus.CREATED


def test_get_session_not_found_raises_404(mem_db: Session) -> None:
    """get_session raises SessionNotFoundError with HTTP 404 metadata."""
    repo = SessionRepository(mem_db)
    missing_id = str(uuid.uuid4())

    with pytest.raises(SessionNotFoundError) as exc_info:
        repo.get_session(missing_id)

    assert exc_info.value.status_code == 404
    assert exc_info.value.error_code == "SESSION_NOT_FOUND"
    assert exc_info.value.session_id == missing_id


def test_finish_session_sets_ended_at_and_is_idempotent(mem_db: Session) -> None:
    """finish_session transitions to FINISHED, records ended_at, and handles 404/409."""
    repo = SessionRepository(mem_db)
    session = repo.create_session(source_language="en", target_language="tr")

    finished = repo.finish_session(session.id)
    assert finished.status == SessionStatus.FINISHED
    assert finished.ended_at is not None
    first_ended_at = finished.ended_at

    # Idempotent repeat call preserves original ended_at.
    finished_again = repo.finish_session(session.id)
    assert finished_again.status == SessionStatus.FINISHED
    assert finished_again.ended_at == first_ended_at

    with pytest.raises(SessionNotFoundError) as not_found_exc:
        repo.finish_session(str(uuid.uuid4()))
    assert not_found_exc.value.status_code == 404

    deleted_session = repo.create_session(
        source_language="tr",
        target_language="en",
        status=SessionStatus.DELETED,
    )
    with pytest.raises(SessionClosedError) as closed_exc:
        repo.finish_session(deleted_session.id)
    assert closed_exc.value.status_code == 409


def test_delete_session_cascades_to_segments_and_raises_404(
    mem_db: Session, mem_session_factory
) -> None:
    """delete_session removes the session and ON DELETE CASCADE deletes its segments."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)

    session = session_repo.create_session(source_language="en", target_language="tr")
    seg1 = segment_repo.add_segment(
        session.id, start_ms=0, end_ms=500, original_text="Hello"
    )
    seg2 = segment_repo.add_segment(
        session.id, start_ms=500, end_ms=1000, original_text="World"
    )

    session_repo.delete_session(session.id)

    with mem_session_factory() as verifier:
        assert verifier.get(MeetingSession, session.id) is None
        assert verifier.get(TranscriptSegment, seg1.id) is None
        assert verifier.get(TranscriptSegment, seg2.id) is None

    with pytest.raises(SessionNotFoundError) as exc_info:
        session_repo.delete_session(session.id)
    assert exc_info.value.status_code == 404


def test_add_segment_increments_sequence_per_session_and_activates(
    mem_db: Session,
) -> None:
    """add_segment assigns 1, 2, 3 per session and promotes CREATED -> ACTIVE."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)

    s1 = session_repo.create_session(source_language="en", target_language="tr")
    s2 = session_repo.create_session(source_language="tr", target_language="en")

    s1_seg1 = segment_repo.add_segment(
        s1.id,
        start_ms=0,
        end_ms=400,
        original_text="Good morning",
        translated_text="Günaydın",
        status=SegmentStatus.SUCCESS,
    )
    s1_seg2 = segment_repo.add_segment(
        s1.id,
        start_ms=400,
        end_ms=900,
        original_text="Let's start",
    )
    s1_seg3 = segment_repo.add_segment(
        s1.id,
        start_ms=900,
        end_ms=1400,
        status=SegmentStatus.FAILED,
        error_code="ASR_TIMEOUT",
    )
    s2_seg1 = segment_repo.add_segment(
        s2.id,
        start_ms=0,
        end_ms=300,
        original_text="Merhaba",
    )

    assert [s1_seg1.sequence_number, s1_seg2.sequence_number, s1_seg3.sequence_number] == [
        1,
        2,
        3,
    ]
    assert s2_seg1.sequence_number == 1
    assert session_repo.get_session(s1.id).status == SessionStatus.ACTIVE
    assert session_repo.get_session(s2.id).status == SessionStatus.ACTIVE


def test_add_segment_missing_session_raises_404(mem_db: Session) -> None:
    """add_segment raises SessionNotFoundError (404) for an unknown session."""
    segment_repo = SegmentRepository(mem_db)

    with pytest.raises(SessionNotFoundError) as exc_info:
        segment_repo.add_segment(str(uuid.uuid4()), start_ms=0, end_ms=500)

    assert exc_info.value.status_code == 404


def test_add_segment_on_closed_session_raises_409_and_writes_nothing(
    mem_db: Session,
) -> None:
    """add_segment rejects finished or deleted sessions with 409 and inserts no rows."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)

    finished = session_repo.create_session(source_language="en", target_language="tr")
    session_repo.finish_session(finished.id)

    deleted = session_repo.create_session(
        source_language="en",
        target_language="tr",
        status=SessionStatus.DELETED,
    )

    for closed_session in (finished, deleted):
        with pytest.raises(SessionClosedError) as exc_info:
            segment_repo.add_segment(closed_session.id, start_ms=0, end_ms=500)
        assert exc_info.value.status_code == 409
        assert exc_info.value.error_code == "SESSION_CLOSED"

        rows = mem_db.scalars(
            select(TranscriptSegment).where(
                TranscriptSegment.session_id == closed_session.id
            )
        ).all()
        assert rows == []


def test_add_segment_rolls_back_completely_on_failure(
    mem_db: Session, mem_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failed add_segment rolls back segment and session status transition atomically."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)
    session = session_repo.create_session(source_language="en", target_language="tr")

    # 1) Validation error leaves session CREATED with zero segments.
    with pytest.raises(SegmentValidationError) as val_exc:
        segment_repo.add_segment(session.id, start_ms=500, end_ms=100)
    assert val_exc.value.status_code == 422

    # 2) Simulate mid-transaction DB failure during commit after CREATED -> ACTIVE mutation.
    def fail_commit() -> None:
        raise OperationalError("COMMIT", {}, Exception("simulated commit failure"))

    monkeypatch.setattr(mem_db, "commit", fail_commit)
    with pytest.raises(OperationalError):
        segment_repo.add_segment(
            session.id, start_ms=0, end_ms=500, original_text="Half-written"
        )
    monkeypatch.undo()

    # Verify via an independent session that nothing partially persisted.
    with mem_session_factory() as verifier:
        persisted_session = verifier.get(MeetingSession, session.id)
        assert persisted_session is not None
        assert persisted_session.status == SessionStatus.CREATED
        segments = verifier.scalars(
            select(TranscriptSegment).where(TranscriptSegment.session_id == session.id)
        ).all()
        assert segments == []

    # Subsequent valid call succeeds cleanly with sequence_number == 1.
    seg = segment_repo.add_segment(
        session.id, start_ms=0, end_ms=500, original_text="Recovered"
    )
    assert seg.sequence_number == 1
    assert session_repo.get_session(session.id).status == SessionStatus.ACTIVE


def test_get_transcript_always_returns_segments_ordered_by_sequence(
    mem_db: Session,
) -> None:
    """get_transcript orders segments ascending by sequence_number regardless of insert order."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)

    session = session_repo.create_session(source_language="en", target_language="tr")

    # Insert segments directly out of sequence_number order: 3, 1, 2.
    mem_db.add_all(
        [
            TranscriptSegment(
                session_id=session.id,
                sequence_number=3,
                start_ms=2000,
                end_ms=3000,
                original_text="Third",
                translated_text="Üçüncü",
                status=SegmentStatus.SUCCESS,
            ),
            TranscriptSegment(
                session_id=session.id,
                sequence_number=1,
                start_ms=0,
                end_ms=1000,
                original_text="First",
                translated_text="Birinci",
                status=SegmentStatus.SUCCESS,
            ),
            TranscriptSegment(
                session_id=session.id,
                sequence_number=2,
                start_ms=1000,
                end_ms=2000,
                original_text="Second",
                translated_text="İkinci",
                status=SegmentStatus.SUCCESS,
            ),
        ]
    )
    mem_db.commit()

    transcript = segment_repo.get_transcript(session.id)
    assert [seg.sequence_number for seg in transcript] == [1, 2, 3]
    assert [seg.original_text for seg in transcript] == ["First", "Second", "Third"]

    with pytest.raises(SessionNotFoundError) as exc_info:
        segment_repo.get_transcript(str(uuid.uuid4()))
    assert exc_info.value.status_code == 404


def test_update_segment_status_transitions_and_error_handling(
    mem_db: Session, mem_session_factory
) -> None:
    """update_segment_status updates status/texts safely and rejects invalid states."""
    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)

    session = session_repo.create_session(source_language="en", target_language="tr")
    seg_ok = segment_repo.add_segment(session.id, start_ms=0, end_ms=500)
    seg_fail = segment_repo.add_segment(
        session.id, start_ms=500, end_ms=1000, original_text="Partial ASR text"
    )

    updated_ok = segment_repo.update_segment_status(
        seg_ok.id,
        SegmentStatus.SUCCESS,
        original_text="Hello team",
        translated_text="Merhaba ekip",
    )
    assert updated_ok.status == SegmentStatus.SUCCESS
    assert updated_ok.original_text == "Hello team"
    assert updated_ok.translated_text == "Merhaba ekip"
    assert updated_ok.error_code is None

    # Omitting original_text keeps the previously captured ASR text intact.
    updated_fail = segment_repo.update_segment_status(
        seg_fail.id,
        SegmentStatus.FAILED,
        error_code="MT_UNAVAILABLE",
    )
    assert updated_fail.status == SegmentStatus.FAILED
    assert updated_fail.error_code == "MT_UNAVAILABLE"
    assert updated_fail.original_text == "Partial ASR text"

    # Invalid transition (FAILED without error_code) raises 422 and leaves DB unchanged.
    with pytest.raises(SegmentValidationError) as val_exc:
        segment_repo.update_segment_status(seg_ok.id, SegmentStatus.FAILED)
    assert val_exc.value.status_code == 422

    with mem_session_factory() as verifier:
        persisted = verifier.get(TranscriptSegment, seg_ok.id)
        assert persisted is not None
        assert persisted.status == SegmentStatus.SUCCESS

    with pytest.raises(SegmentNotFoundError) as not_found_exc:
        segment_repo.update_segment_status(str(uuid.uuid4()), SegmentStatus.SUCCESS)
    assert not_found_exc.value.status_code == 404


def test_pydantic_schemas_contract_fields_and_validation(mem_db: Session) -> None:
    """Verify Pydantic schemas validate invariants and serialize all API fields."""
    req_session = SessionCreateRequest(source_language=" en ", target_language=" tr ")
    assert req_session.source_language == "en"
    assert req_session.target_language == "tr"

    with pytest.raises(ValidationError):
        SegmentCreateRequest(start_ms=500, end_ms=400)

    with pytest.raises(ValidationError):
        SegmentCreateRequest(
            start_ms=0, end_ms=100, status=SegmentStatus.FAILED, error_code=None
        )

    with pytest.raises(ValidationError):
        SegmentStatusUpdateRequest(status=SegmentStatus.SUCCESS, error_code="ERR")

    session_repo = SessionRepository(mem_db)
    segment_repo = SegmentRepository(mem_db)
    session = session_repo.create_session(
        source_language=req_session.source_language,
        target_language=req_session.target_language,
    )
    segment = segment_repo.add_segment(
        session.id,
        start_ms=0,
        end_ms=750,
        original_text="Welcome",
        translated_text="Hoş geldiniz",
        status=SegmentStatus.SUCCESS,
    )

    session_dto = SessionResponse.model_validate(session)
    assert session_dto.session_id == session.id
    assert session_dto.status == SessionStatus.ACTIVE

    seg_dto = SegmentResponse.from_model(segment, session=session)
    dumped = seg_dto.model_dump()
    assert set(dumped.keys()) >= {
        "segment_id",
        "session_id",
        "sequence_number",
        "start_ms",
        "end_ms",
        "source_language",
        "target_language",
        "original_text",
        "translated_text",
        "status",
        "error_code",
    }
    assert dumped["segment_id"] == segment.id
    assert dumped["session_id"] == session.id
    assert dumped["sequence_number"] == 1
    assert dumped["source_language"] == "en"
    assert dumped["target_language"] == "tr"
    assert dumped["error_code"] is None

    transcript_dto = TranscriptResponse.from_models(session, [segment])
    assert transcript_dto.session_id == session.id
    assert len(transcript_dto.segments) == 1
    assert transcript_dto.segments[0].segment_id == segment.id


def test_get_db_dependency_injection_and_rollback(
    mem_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify get_db yields a session, rolls back on errors, closes, and wires repos."""
    reset_default_engine()
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

    try:
        # Normal lifecycle through get_db + repository DI providers.
        gen = get_db()
        db = next(gen)
        Base.metadata.create_all(db.get_bind())

        s_repo = get_session_repository(db)
        seg_repo = get_segment_repository(db)
        assert isinstance(s_repo, SessionRepository)
        assert isinstance(seg_repo, SegmentRepository)

        created = s_repo.create_session(source_language="en", target_language="tr")
        assert s_repo.get_session(created.id).id == created.id

        # Exhaust generator cleanly (triggers finally: db.close()).
        assert next(gen, None) is None

        # Error lifecycle: unhandled exception triggers db.rollback() and db.close().
        err_gen = get_db()
        err_db = next(err_gen)
        rollback_called = False
        close_called = False
        orig_rollback = err_db.rollback
        orig_close = err_db.close

        def tracked_rollback() -> None:
            nonlocal rollback_called
            rollback_called = True
            orig_rollback()

        def tracked_close() -> None:
            nonlocal close_called
            close_called = True
            orig_close()

        monkeypatch.setattr(err_db, "rollback", tracked_rollback)
        monkeypatch.setattr(err_db, "close", tracked_close)

        with pytest.raises(RuntimeError, match="boom"):
            err_gen.throw(RuntimeError("boom"))

        assert rollback_called is True
        assert close_called is True
    finally:
        reset_default_engine()
