import uuid
from sqlalchemy import Column, String, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class GitIdentity(Base):
    __tablename__ = "git_identities"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    identity_type = Column(String(20), nullable=False)  # "EMAIL" | "USERNAME" | "NAME"
    identity_value = Column(String(255), nullable=False)  # Lowercase & trimmed
    is_primary = Column(Boolean, default=False)
    # How we know this identity belongs to the user: GITHUB_VERIFIED (an email GitHub confirmed for their account),
    # USER_CLAIMED (they typed it), PM_MAPPED (a PM matched it by hand), AUTO (derived from their profile).
    source = Column(String(20), default="AUTO")

    user = relationship("User", back_populates="git_identities")

    __table_args__ = (
        UniqueConstraint("identity_type", "identity_value", name="uq_git_identity"),
    )
