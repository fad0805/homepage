from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import relationship

from db.base import Base


class PlannerFeedToken(Base):
    """The secret token that publishes one account's planner as an iCal feed.

    The token is stored as-is because the owner must be able to copy the URL
    again later. It grants read-only access to that account's planner only.
    """

    __tablename__ = "planner_feed_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    token = Column(String(64), unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    last_ip = Column(String(45), nullable=True)

    user = relationship("User")
