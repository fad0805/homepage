from sqlalchemy import (
    JSON,
    Boolean,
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
    text,
)

from db.base import Base


class Reminder(Base):
    """One scheduled notification time for a routine or a planner task.

    ``time_of_day`` is stored as the owner's local wall-clock time (KST,
    ``HH:MM``). The dispatcher converts it to UTC for the actual fire date, so
    the alarm keeps its local meaning across daylight-saving-free KST.
    """

    __tablename__ = "reminders"
    __table_args__ = (
        # Routine alarms (and task alarms without a date) repeat on every due
        # day, so their uniqueness ignores the date. Dated task alarms are
        # unique per date. Two partial indexes keep both cases exact in
        # PostgreSQL and SQLite.
        Index(
            "uq_reminders_source_time_nodate",
            "user_id",
            "source_type",
            "source_id",
            "time_of_day",
            unique=True,
            postgresql_where=text("reminder_date IS NULL"),
            sqlite_where=text("reminder_date IS NULL"),
        ),
        Index(
            "uq_reminders_source_date_time",
            "user_id",
            "source_type",
            "source_id",
            "reminder_date",
            "time_of_day",
            unique=True,
            postgresql_where=text("reminder_date IS NOT NULL"),
            sqlite_where=text("reminder_date IS NOT NULL"),
        ),
        Index(
            "ix_reminders_user_source",
            "user_id",
            "source_type",
            "source_id",
        ),
        Index("ix_reminders_enabled", "enabled"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # "routine" or "task". The source row is resolved separately because these
    # live in different tables and cannot share one foreign key.
    source_type = Column(String(16), nullable=False)
    source_id = Column(Integer, nullable=False)
    # ``None`` means "every due day" (routines, and daily task reminders).
    # A task alarm may instead target one specific date.
    reminder_date = Column(Date, nullable=True)
    time_of_day = Column(String(5), nullable=False)
    enabled = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(
        DateTime,
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ReminderDelivery(Base):
    """Delivery attempt log for one reminder on one local calendar date."""

    __tablename__ = "reminder_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "reminder_id",
            "fire_date",
            "scheduled_at",
            name="uq_reminder_deliveries_target",
        ),
        Index(
            "ix_reminder_deliveries_user_source",
            "user_id",
            "source_type",
            "source_id",
        ),
        Index("ix_reminder_deliveries_scheduled_at", "scheduled_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    reminder_id = Column(
        Integer,
        ForeignKey("reminders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_type = Column(String(16), nullable=False)
    source_id = Column(Integer, nullable=False)
    # The KST date the alarm belongs to. ``scheduled_at`` is the UTC instant.
    fire_date = Column(Date, nullable=False)
    scheduled_at = Column(DateTime, nullable=False)
    sent_at = Column(DateTime, nullable=True)
    # pending, sent, failed, missing_subscription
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
    # Per-device delivery state. Successful/gone subscriptions are not retried;
    # failed devices are retried on later ticks without duplicating the ones
    # that already received the notification.
    delivered_subscription_ids = Column(JSON, nullable=True)
    failed_subscription_ids = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)


class PushSubscription(Base):
    """A browser Web Push endpoint registered by one signed-in user."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "endpoint",
            name="uq_push_subscriptions_endpoint",
        ),
        Index(
            "ix_push_subscriptions_user_active",
            "user_id",
            "disabled_at",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    endpoint = Column(Text, nullable=False)
    p256dh = Column(String(255), nullable=False)
    auth = Column(String(255), nullable=False)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(
        DateTime,
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    last_success_at = Column(DateTime, nullable=True)
    disabled_at = Column(DateTime, nullable=True)
