from ninja import Schema
import uuid
from datetime import datetime
from typing import List

DEFAULT_MAX_RETRIES = 5
DEFAULT_BACKOFF_IN_MS = 1000
PENDING_STATUS="pending"

class CreateRequestSchema(Schema):
    url: str
    method: str
    body: dict | None = None
    max_retries: int | None = DEFAULT_MAX_RETRIES
    backoff_ms: int | None = DEFAULT_BACKOFF_IN_MS

class InitialResponse(Schema):
    id: uuid.UUID
    status: str = PENDING_STATUS

class AttemptsOut(Schema):
    id: uuid.UUID
    attempt_number: int
    status: str
    created_at: datetime

class RequestAttemptOut(Schema):
    id: uuid.UUID
    url: str
    method: str
    body: dict | None
    max_retries: int
    backoff_ms: int
    status: str
    attempt_count: int
    attempts: List[AttemptsOut]
    next_retry_at: datetime | None = None
    last_error: str | None = None
    result: dict | None = None
    created_at: datetime
    updated_at: datetime | None


class RequestResponseSchema(Schema):
    id: uuid.UUID
    url: str
    method: str
    body: dict | None
    max_retries: int
    backoff_ms: int
    status: str
    attempt_count: int
    next_retry_at: datetime | None = None
    last_error: str | None = None
    result: dict | None = None
    created_at: datetime
    updated_at: datetime | None

    class Config:
        from_attributes=True

class Response(Schema):
    status: str
    message: str
    data: RequestResponseSchema | None = None
    error: str | None = None
