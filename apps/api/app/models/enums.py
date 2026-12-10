from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"


class WorkspaceRole(str, enum.Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class DocumentStatus(str, enum.Enum):
    PENDING = "pending"
    UPLOADING = "uploading"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class SummaryKind(str, enum.Enum):
    SHORT = "short"
    DETAILED = "detailed"
    EXECUTIVE = "executive"
    KEY_POINTS = "key_points"
    ACTION_ITEMS = "action_items"
    SECTION_WISE = "section_wise"


class StudioArtifactKind(str, enum.Enum):
    QUIZ = "quiz"
    FLASHCARDS = "flashcards"
    EXTRACTION = "extraction"


class FeedbackRating(str, enum.Enum):
    UP = 1
    DOWN = -1
