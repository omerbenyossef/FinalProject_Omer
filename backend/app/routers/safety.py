"""Report and block.

Two halves of the same idea: a block is what one player does about another
without involving anybody, and a report is what they do when somebody else
has to look. The reported player is never told who reported them — the only
place reporter_id is read is the admin screen.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..auth import get_current_user, require_active
from ..database import get_db
from ..email_utils import send_email
from ..push_utils import notify_user
from ..safety import i_blocked

router = APIRouter(tags=["safety"])

# One report per reporter per player per day. Somebody with a genuine second
# thing to say the same afternoon can say it in the details of the first; the
# limit is there so a row cannot be used to bury somebody.
REPORT_COOLDOWN = timedelta(hours=24)
# Three different people is the point where this stops being an argument
# between two players.
NEEDS_REVIEW_REPORTERS = 3
SUSPEND_DAYS = 7

REASON_LABELS = {
    "no_show": ("לא הגיע/ה למשחק", "Didn't show up"),
    "abusive": ("התנהגות פוגענית", "Abusive or rude"),
    "fake_score": ("דיווח תוצאה שקרית", "Faked a score"),
    "fake_profile": ("פרופיל מזויף", "Fake profile"),
    "other": ("משהו אחר", "Something else"),
}


def _admin_emails(db: Session) -> list[str]:
    import os

    configured = os.environ.get("ADMIN_EMAIL", "").strip()
    return [configured] if configured else []


def _app_url() -> str:
    import os

    return os.environ.get("APP_URL", "https://rallyou.com").rstrip("/")


# ---- Blocks ---------------------------------------------------------------


@router.get("/blocks", response_model=list[schemas.BlockedPlayerOut])
def my_blocks(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Only the ones I blocked. Somebody who blocked me is not my list to
    manage, and showing them would tell me they did it."""
    rows = (
        db.query(models.Block)
        .options(joinedload(models.Block.blocked))
        .filter(models.Block.blocker_id == current_user.id)
        .order_by(models.Block.created_at.desc())
        .all()
    )
    return [
        schemas.BlockedPlayerOut(
            user=schemas.MemberOut.model_validate(row.blocked), created_at=row.created_at
        )
        for row in rows
        if row.blocked
    ]


@router.post("/blocks", response_model=schemas.MessageOut, status_code=201)
def block_player(
    payload: schemas.BlockCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="אי אפשר לחסום את עצמך")
    person = db.query(models.User).filter(models.User.id == payload.user_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="השחקן לא נמצא")

    existing = (
        db.query(models.Block)
        .filter(
            models.Block.blocker_id == current_user.id,
            models.Block.blocked_id == person.id,
        )
        .first()
    )
    if not existing:
        db.add(models.Block(blocker_id=current_user.id, blocked_id=person.id))

    # A friendly nobody has played yet is an invitation, not a fixture: a
    # block should take it off both screens. League matches are left exactly
    # where they are — see safety.py.
    db.query(models.Match).filter(
        models.Match.kind == models.MatchKind.friendly,
        models.Match.status == models.MatchStatus.pending,
        or_(
            (models.Match.player1_id == current_user.id)
            & (models.Match.player2_id == person.id),
            (models.Match.player1_id == person.id)
            & (models.Match.player2_id == current_user.id),
        ),
    ).update({models.Match.invite_status: models.FriendlyInviteStatus.declined})

    db.commit()
    return schemas.MessageOut(message="נחסם")


@router.delete("/blocks/{user_id}", response_model=schemas.MessageOut)
def unblock_player(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    db.query(models.Block).filter(
        models.Block.blocker_id == current_user.id,
        models.Block.blocked_id == user_id,
    ).delete()
    db.commit()
    return schemas.MessageOut(message="הוסר החסימה")


# ---- Reports --------------------------------------------------------------


@router.post("/reports", response_model=schemas.MessageOut, status_code=201)
def create_report(
    payload: schemas.ReportCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    require_active(current_user)
    if payload.reason not in models.REPORT_REASONS:
        raise HTTPException(status_code=400, detail="סיבה לא תקינה")
    if payload.reported_id == current_user.id:
        raise HTTPException(status_code=400, detail="אי אפשר לדווח על עצמך")
    details = (payload.details or "").strip()
    if payload.reason == "other" and not details:
        raise HTTPException(status_code=400, detail="כדי לדווח על משהו אחר צריך לכתוב מה קרה")

    person = (
        db.query(models.User)
        .filter(models.User.id == payload.reported_id, models.User.deleted_at.is_(None))
        .first()
    )
    if not person:
        raise HTTPException(status_code=404, detail="השחקן לא נמצא")

    recent = (
        db.query(models.Report)
        .filter(
            models.Report.reporter_id == current_user.id,
            models.Report.reported_id == person.id,
            models.Report.created_at > datetime.utcnow() - REPORT_COOLDOWN,
        )
        .first()
    )
    if recent:
        raise HTTPException(
            status_code=429, detail="כבר דיווחת על השחקן הזה היום. אנחנו בודקים את זה."
        )

    match = None
    if payload.match_id:
        match = db.query(models.Match).filter(models.Match.id == payload.match_id).first()

    report = models.Report(
        reporter_id=current_user.id,
        reported_id=person.id,
        reason=payload.reason,
        details=details or None,
        match_id=match.id if match else None,
        status="open",
    )
    db.add(report)

    # A score somebody says is invented stops counting until an admin says
    # otherwise. The result itself is left alone — it is evidence.
    if payload.reason == "fake_score" and match is not None:
        match.under_review = True

    db.commit()
    db.refresh(report)

    # Three different people is no longer a disagreement.
    reporters = {
        r.reporter_id
        for r in db.query(models.Report)
        .filter(models.Report.reported_id == person.id, models.Report.status == "open")
        .all()
    }
    urgent = len(reporters) >= NEEDS_REVIEW_REPORTERS
    if urgent and not person.needs_review:
        person.needs_review = True
        db.commit()

    _email_admins(db, report, person, current_user, urgent=urgent)
    return schemas.MessageOut(message="תודה. נבדוק את זה.")


def _email_admins(
    db: Session,
    report: models.Report,
    person: models.User,
    reporter: models.User,
    *,
    urgent: bool,
) -> None:
    """Best effort: a report that is saved but whose email failed is still a
    report, so nothing here is allowed to take the request down with it."""
    reason_en = REASON_LABELS.get(report.reason, ("", report.reason))[1]
    subject = f"New report · {reason_en} · {person.name}"
    if urgent:
        subject = f"URGENT · 3 reporters · {person.name}"
    link = f"{_app_url()}/admin/reports/{person.id}"
    details = (report.details or "").strip() or "—"
    html = (
        f"<p><b>{reason_en}</b></p>"
        f"<p>Reported: {person.name} (#{person.id})<br>"
        f"By: {reporter.name} (#{reporter.id})</p>"
        f"<p>{details}</p>"
        f'<p><a href="{link}">Open in Rally</a></p>'
    )
    for address in _admin_emails(db):
        try:
            send_email(address, subject, html)
        except Exception:
            pass


# ---- Admin ----------------------------------------------------------------


def _require_admin(user: models.User) -> None:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="רק מפעיל האפליקציה יכול לגשת למסך הזה")


def _reason_label(reason: str) -> str:
    return REASON_LABELS.get(reason, ("", reason))[1]


@router.get("/ops/reports", response_model=schemas.ReportsListOut)
def list_reports(
    status: str = "open",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """One row per reported player, not per report."""
    _require_admin(current_user)
    query = db.query(models.Report).options(
        joinedload(models.Report.reported), joinedload(models.Report.reporter)
    )
    query = (
        query.filter(models.Report.status == "open")
        if status == "open"
        else query.filter(models.Report.status != "open")
    )
    reports = query.order_by(models.Report.created_at.desc()).all()

    by_person: dict[int, list[models.Report]] = {}
    for report in reports:
        if not report.reported:
            continue
        by_person.setdefault(report.reported_id, []).append(report)

    rows: list[schemas.ReportRowOut] = []
    for person_id, items in by_person.items():
        person = items[0].reported
        latest = items[0]
        rows.append(
            schemas.ReportRowOut(
                user=schemas.MemberOut.model_validate(person),
                reports=len(items),
                reporters=len({r.reporter_id for r in items}),
                needs_review=bool(person.needs_review),
                latest_reason=_reason_label(latest.reason),
                latest_reporter=latest.reporter.name if latest.reporter else "",
                latest_at=latest.created_at,
                outcome=None if status == "open" else latest.status,
                resolved_at=None if status == "open" else latest.resolved_at,
            )
        )

    if status == "open":
        # The ones three people have flagged go first; after that the one that
        # has been waiting longest, because 24 hours is the promise.
        rows.sort(key=lambda r: (not r.needs_review, r.latest_at or datetime.utcnow()))
    else:
        rows.sort(key=lambda r: r.resolved_at or datetime.min, reverse=True)

    if status != "open":
        return schemas.ReportsListOut(rows=rows)
    # The sub-line answers "how long has the oldest one been waiting", so it
    # is the oldest REPORT, not the newest one of the oldest player.
    oldest = min((r.created_at for r in reports if r.created_at), default=None)
    return schemas.ReportsListOut(
        rows=rows, open_count=len(reports), oldest_at=oldest
    )


def _item_out(report: models.Report) -> schemas.ReportDetailItemOut:
    match = report.match
    score = None
    reported_by = None
    league_name = None
    round_number = None
    if match is not None:
        league_name = match.league.name if match.league else None
        round_number = match.round_number
        if match.sets:
            score = " ".join(
                f"{s.get('player1_games')}-{s.get('player2_games')}" for s in match.sets
            )
        if match.reported_by:
            who = report.reported if report.reported_id == match.reported_by else None
            reported_by = who.name if who else None
    return schemas.ReportDetailItemOut(
        id=report.id,
        reason=_reason_label(report.reason),
        details=report.details,
        reporter_name=report.reporter.name if report.reporter else "",
        created_at=report.created_at,
        status=report.status,
        match_id=report.match_id,
        league_name=league_name,
        round_number=round_number,
        match_score=score,
        match_reported_by=reported_by,
    )


@router.get("/ops/reports/{player_id}", response_model=schemas.ReportDetailOut)
def report_detail(
    player_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _require_admin(current_user)
    person = db.query(models.User).filter(models.User.id == player_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="השחקן לא נמצא")

    reports = (
        db.query(models.Report)
        .options(
            joinedload(models.Report.reporter),
            joinedload(models.Report.reported),
            joinedload(models.Report.match).joinedload(models.Match.league),
        )
        .filter(models.Report.reported_id == player_id)
        .order_by(models.Report.created_at.desc())
        .all()
    )
    current = [r for r in reports if r.status == "open"]
    earlier = [r for r in reports if r.status != "open"]
    return schemas.ReportDetailOut(
        user=schemas.MemberOut.model_validate(person),
        joined_at=person.created_at,
        open_reports=len(current),
        reporters=len({r.reporter_id for r in current}),
        needs_review=bool(person.needs_review),
        suspended_until=person.suspended_until,
        banned=person.banned_at is not None,
        current=[_item_out(r) for r in current],
        earlier=[_item_out(r) for r in earlier],
    )


@router.post("/ops/reports/{player_id}/action", response_model=schemas.MessageOut)
def act_on_reports(
    player_id: int,
    payload: schemas.ReportActionIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """One decision answers every open report on that player. Four reports are
    four accounts of the same person, not four separate questions."""
    _require_admin(current_user)
    if payload.action not in ("dismiss", "warn", "suspend", "ban"):
        raise HTTPException(status_code=400, detail="פעולה לא תקינה")
    person = db.query(models.User).filter(models.User.id == player_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="השחקן לא נמצא")

    open_reports = (
        db.query(models.Report)
        .filter(models.Report.reported_id == player_id, models.Report.status == "open")
        .all()
    )
    if not open_reports:
        raise HTTPException(status_code=400, detail="אין דיווחים פתוחים על השחקן הזה")

    note = (payload.note or "").strip()
    status_map = {
        "dismiss": "dismissed",
        "warn": "warned",
        "suspend": "suspended",
        "ban": "banned",
    }
    now = datetime.utcnow()
    for report in open_reports:
        report.status = status_map[payload.action]
        report.resolved_at = now
        report.resolved_by = current_user.id
        report.admin_note = note or None
        # Dismissing a faked-score report puts the result back in the table.
        if payload.action == "dismiss" and report.match_id:
            match = db.query(models.Match).filter(models.Match.id == report.match_id).first()
            if match is not None:
                match.under_review = None

    person.needs_review = None

    if payload.action == "suspend":
        person.suspended_until = now + timedelta(days=SUSPEND_DAYS)
    if payload.action == "ban":
        person.banned_at = now
        # Out of every league that has not finished. Results already in the
        # table stay: they are other people's record too.
        db.query(models.LeagueMembership).filter(
            models.LeagueMembership.user_id == person.id
        ).delete()

    if payload.action != "dismiss":
        _tell_the_player(db, person, payload.action, note)

    # Everyone who reported hears that somebody looked. Never what was done:
    # that is between us and the player it was done to.
    for reporter_id in {r.reporter_id for r in open_reports}:
        notify_user(
            db,
            reporter_id,
            "תודה, בדקנו את הדיווח",
            "טיפלנו בפנייה שלך.",
            "/",
            type="report_reviewed",
            title_en="Thanks, we reviewed your report",
            body_en="We have looked into it.",
        )

    db.commit()
    return schemas.MessageOut(message="בוצע")


def _tell_the_player(db: Session, person: models.User, action: str, note: str) -> None:
    bodies = {
        "warn": (
            "קיבלנו דיווח על ההתנהגות שלך. נשמח שתשמור על Rally נעים לכולם.",
            "We received a report about your behaviour. Please keep Rally friendly.",
        ),
        "suspend": (
            "החשבון שלך מושהה לשבוע בעקבות דיווח.",
            "Your account is paused for a week following a report.",
        ),
        "ban": (
            "החשבון שלך נחסם בעקבות דיווח.",
            "Your account has been blocked following a report.",
        ),
    }
    body_he, body_en = bodies[action]
    if note:
        body_he = f"{body_he}\n{note}"
        body_en = f"{body_en}\n{note}"
    notify_user(
        db,
        person.id,
        "הודעה מ-Rally",
        body_he,
        "/",
        type="moderation",
        title_en="A message from Rally",
        body_en=body_en,
    )


@router.post("/ops/reports/{report_id}/remove-score", response_model=schemas.MessageOut)
def remove_reported_score(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Clear a result that was reported as invented, so the two of them can
    enter it again. The match goes back to being unplayed."""
    _require_admin(current_user)
    report = db.query(models.Report).filter(models.Report.id == report_id).first()
    if not report or not report.match_id:
        raise HTTPException(status_code=404, detail="אין משחק מקושר לדיווח הזה")
    match = db.query(models.Match).filter(models.Match.id == report.match_id).first()
    if not match:
        raise HTTPException(status_code=404, detail="המשחק לא נמצא")

    match.sets = None
    match.corrected_sets = None
    match.player1_score = None
    match.player2_score = None
    match.status = models.MatchStatus.pending
    match.reported_by = None
    match.confirmed_by = None
    match.confirmed_at = None
    match.played_at = None
    match.under_review = None
    db.commit()
    return schemas.MessageOut(message="התוצאה נמחקה")
