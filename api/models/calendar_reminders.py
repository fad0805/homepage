from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)

from db.base import Base


class CalendarNotificationDelivery(Base):
    """Dedupe/retry row for one D-day interval or anniversary alarm."""

    __tablename__ = "calendar_notification_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "source_type",
            "source_id",
            "source_detail",
            "fire_date",
            "scheduled_at",
            name="uq_calendar_notification_deliveries_target",
        ),
        Index(
            "ix_calendar_notification_deliveries_user_source",
            "user_id",
            "source_type",
            "source_id",
        ),
        Index(
            "ix_calendar_notification_deliveries_scheduled_at",
            "scheduled_at",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # "date_marker" or "special_date"
    source_type = Column(String(16), nullable=False)
    source_id = Column(Integer, nullable=False)
    # "base" or "<unit>:<value>" (for example "day:100", "year:1")
    source_detail = Column(String(32), nullable=False)
    fire_date = Column(Date, nullable=False)
    scheduled_at = Column(DateTime, nullable=False)
    sent_at = Column(DateTime, nullable=True)
    status = Column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    attempts = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    delivered_subscription_ids = Column(JSON, nullable=True)
    failed_subscription_ids = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)
