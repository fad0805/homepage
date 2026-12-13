from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import relationship

from db.base import Base


class TickTickAccount(Base):
    """One OAuth link between a user and their TickTick account.

    The planner reads only open tasks (``status == 0``) through the official
    Open API, because TickTick's iCal feed does not expose completion.
    """

    __tablename__ = "ticktick_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    scope = Column(String(64), nullable=True)
    enabled = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    cache_text = Column(Text, nullable=True)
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
