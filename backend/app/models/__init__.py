"""Every model is imported here, so that Alembic sees all tables."""

from app.models.algorithm import AlgorithmConfig, ConfigStatus, ModelRun, RunStatus
from app.models.audit import AuditEntry
from app.models.auth import PasswordResetToken, UserSession
from app.models.base import Base
from app.models.catalog import Category, Content, ContentType, Level, Status, Tag, content_tags
from app.models.encoder import TextVector
from app.models.evaluation import EvaluationConfig, EvaluationResult, EvaluationRun
from app.models.event import Event, EventType
from app.models.feedback import Feedback
from app.models.progress import Progress
from app.models.recommendation import RecommendationLog
from app.models.user import Role, User

__all__ = [
    "AlgorithmConfig",
    "AuditEntry",
    "Base",
    "Category",
    "ConfigStatus",
    "Content",
    "ContentType",
    "EvaluationConfig",
    "EvaluationResult",
    "EvaluationRun",
    "Event",
    "EventType",
    "Feedback",
    "Level",
    "ModelRun",
    "PasswordResetToken",
    "Progress",
    "RecommendationLog",
    "Role",
    "RunStatus",
    "Status",
    "Tag",
    "TextVector",
    "User",
    "UserSession",
    "content_tags",
]
