"""Who may not see whom.

A block is symmetric: whichever of the two pressed the button, neither of
them turns up in the other's search, open games, join list or invitations.
Every query that lets one player discover another asks here first, so the
rule lives in one place rather than in nine nearly-identical filters.

What a block deliberately does NOT touch is a league match that already
exists. Deleting it would take a result out of a table six other people are
standing in; those matches stay, and read as ordinary matches.
"""

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import models


def blocked_ids(db: Session, user_id: int | None) -> set[int]:
    """Everyone this player cannot see, in either direction."""
    if not user_id:
        return set()
    rows = (
        db.query(models.Block)
        .filter(
            or_(models.Block.blocker_id == user_id, models.Block.blocked_id == user_id)
        )
        .all()
    )
    out: set[int] = set()
    for row in rows:
        out.add(row.blocked_id if row.blocker_id == user_id else row.blocker_id)
    return out


def is_blocked(db: Session, a_id: int | None, b_id: int | None) -> bool:
    if not a_id or not b_id:
        return False
    return (
        db.query(models.Block)
        .filter(
            or_(
                (models.Block.blocker_id == a_id) & (models.Block.blocked_id == b_id),
                (models.Block.blocker_id == b_id) & (models.Block.blocked_id == a_id),
            )
        )
        .first()
        is not None
    )


def i_blocked(db: Session, me_id: int | None, other_id: int | None) -> bool:
    """Whether *I* am the one who blocked them — the player page needs to know
    which way round it was before it offers to undo it."""
    if not me_id or not other_id:
        return False
    return (
        db.query(models.Block)
        .filter(models.Block.blocker_id == me_id, models.Block.blocked_id == other_id)
        .first()
        is not None
    )
