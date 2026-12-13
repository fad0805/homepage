from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from db.base import Base


class CalendarSource(Base):
    """A read-only external calendar shown inside one account's planner.

    Google Calendar and TickTick publish iCal feeds; public holidays come from
    the KASI special-day API. The raw feed and its validators are cached here so
    a planner read never has to hit the network twice within the TTL.
    """

    __tablename__ = "calendar_sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # google | ticktick | holiday
    provider = Column(String(16), nullable=False)
    name = Column(String(80), nullable=False)
    color = Column(String(7), nullable=True)
    feed_url = Column(Text, nullable=True)
    enabled = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    cache_text = Column(Text, nullable=True)
    etag = Column(String(255), nullable=True)
    last_modified = Column(String(255), nullable=True)
    fetched_at = Column(DateTime, nullable=True)
    last_error = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(
        DateTime,
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    user = relationship("User")

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "provider",
            name="uq_calendar_sources_user_provider",
        ),
        Index(
            "ix_calendar_sources_user_enabled",
            "user_id",
            "enabled",
        ),
    )
