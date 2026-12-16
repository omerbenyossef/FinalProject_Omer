import math
import random
import string
import secrets
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..auth import get_current_user
from ..safety import blocked_ids, is_blocked
from ..database import get_db
from ..match_sides import in_pair, mine as match_mine
from ..match_cleanup import purge_match_references
from ..push_utils import notify_user
from ..rating_utils import get_rating, match_winner_id, round_to_half
from .matches import _auto_confirm_overdue

router = APIRouter(prefix="/leagues", tags=["leagues"])


def _week_end_saturday(dt: datetime) -> datetime:
    # Matches the frontend's formatWeekLabel week-boundary convention
    # (JS Date.getDay(): Sunday=0 ... Saturday=6).
    js_day = (dt.weekday() + 1) % 7
    days_until_saturday = (6 - js_day + 7) % 7
    return dt + timedelta(days=days_until_saturday)


def _current_round_number(schedule_started_at, round_length_days: int = 7, now: datetime | None = None):
    if schedule_started_at is None:
        return None
    now = now or datetime.utcnow()
    round1_end = _week_end_saturday(schedule_started_at)
    if now.date() <= round1_end.date():
        return 1
    offset_days = (now.date() - round1_end.date()).days
    return 2 + (offset_days - 1) // round_length_days


# "Best of 1" was dropped as a choice — courts here are booked by the hour,
# so the format is picked by how long the slot is (an hour ≈ best of 3, two
# hours ≈ best of 5), and "best of 1" doesn't correspond to a real booking
# increment. Leagues created before this change may still have best_of=1;
# they keep working, this only blocks it going forward.
VALID_BEST_OF = (3, 5)
VALID_ROUND_LENGTH_DAYS = (7, 14)


def _validate_rules(best_of: int | None, round_length_days: int | None) -> None:
    if best_of is not None and best_of not in VALID_BEST_OF:
        raise HTTPException(status_code=400, detail="פורמט המשחק חייב להיות שעה (עד 3 סטים) או שעתיים (עד 5 סטים)")
    if round_length_days is not None and round_length_days not in VALID_ROUND_LENGTH_DAYS:
        raise HTTPException(status_code=400, detail="תדירות לוח המשחקים חייבת להיות שבועית או דו-שבועית")


def _validate_capacity(capacity: int | None, current_member_count: int | None = None) -> None:
    if capacity is None:
        return
    if capacity < 2:
        raise HTTPException(status_code=400, detail="בליגה צריכים להיות לפחות 2 מקומות")
    if current_member_count is not None and capacity < current_member_count:
        raise HTTPException(status_code=400, detail="אי אפשר לקבוע קיבולת נמוכה ממספר החברים הנוכחי")


def _validate_planned_rounds(planned_rounds: int | None) -> None:
    if planned_rounds is not None and planned_rounds < 1:
        raise HTTPException(status_code=400, detail="מספר המחזורים המתוכנן חייב להיות לפחות 1")


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _my_active_pair(db: Session, user_id: int, sport_id: int, pair_id: int | None):
    """The pair the player is looking through, if it really is theirs. Never
    trust the id on the query string: it names whose numbers we are about to
    judge a player by."""
    if not pair_id:
        return None
    return (
        db.query(models.Pair)
        .filter(
            models.Pair.id == pair_id,
            models.Pair.sport_id == sport_id,
            models.Pair.status == models.PairStatus.active,
            or_(models.Pair.player_a_id == user_id, models.Pair.player_b_id == user_id),
        )
        .first()
    )


def _entrant_level(db: Session, user_id: int, sport_id: int, pair_id: int | None, is_doubles: bool):
    """Whose level a league's range is measured against.

    In a doubles league the entrant is the pair, not the person: a 3.0 plays
    in a 4.0 league beside a 5.0 because together they are a 4.0 team. The
    join endpoint has always known this; the listing and the preview did not,
    so a pair that could join perfectly well was filed under "outside my
    range" by one of its members' personal numbers.

    None means "no claim": a doubles league looked at without a pair, or a
    pair whose members have not both been rated. Nothing is then called out
    of range — what is in the way is the partner or the questionnaire, and
    the join flow says so in those words.
    """
    if is_doubles:
        pair = _my_active_pair(db, user_id, sport_id, pair_id)
        return round_to_half(pair.level) if pair and pair.level is not None else None
    rating = get_rating(db, user_id, sport_id)
    return round_to_half(rating.level) if rating else None


def _validate_level_range(level_min: float | None, level_max: float | None) -> None:
    for value in (level_min, level_max):
        if value is None:
            continue
        if value < models.RATING_MIN or value > models.RATING_MAX or (value * 2) % 1 != 0:
            raise HTTPException(status_code=400, detail="טווח הדירוג חייב להיות בין 1.5 ל-7.0 בקפיצות של חצי")
    if level_min is not None and level_max is not None and level_min > level_max:
        raise HTTPException(status_code=400, detail="הרמה המינימלית לא יכולה להיות גבוהה מהמקסימלית")


def _compute_my_standing(league: models.League, user_id: int, matches: list[models.Match]):
    stats = {m.user_id: {"wins": 0, "losses": 0, "points": 0} for m in league.memberships}
    for match in matches:
        # A finished match stays part of both players' standing even after
        # one of them leaves the league — leaving only drops future
        # scheduling, not history that already happened.
        for uid in (match.player1_id, match.player2_id):
            stats.setdefault(uid, {"wins": 0, "losses": 0, "points": 0})
        p1, p2 = stats[match.player1_id], stats[match.player2_id]
        winner_id = match_winner_id(match)
        if winner_id is None:
            continue
        if winner_id == match.player1_id:
            p1["wins"] += 1
            p1["points"] += 3
            p2["losses"] += 1
        else:
            p2["wins"] += 1
            p2["points"] += 3
            p1["losses"] += 1

    ordered = sorted(stats.items(), key=lambda kv: (-kv[1]["points"], -kv[1]["wins"]))
    rank = next((i + 1 for i, (uid, _) in enumerate(ordered) if uid == user_id), None)
    if rank is None:
        return None

    my = stats[user_id]
    played = my["wins"] + my["losses"]
    win_rate = round(my["wins"] / played * 100) if played else None
    return rank, len(ordered), my["wins"], my["losses"], win_rate


def _compute_my_next_match(db: Session, league: models.League, user_id: int):
    my_match_filter = match_mine(user_id)
    match = (
        db.query(models.Match)
        .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
        .filter(
            models.Match.league_id == league.id,
            models.Match.status == models.MatchStatus.pending,
            my_match_filter,
        )
        .order_by(models.Match.created_at.asc())
        .first()
    )
    if not match:
        return None
    opponent = match.player2 if match.player1_id == user_id else match.player1
    return schemas.MyNextMatchSummary(opponent_name=opponent.name, round_number=match.round_number)


def _to_league_out(
    league: models.League,
    db: Session | None = None,
    current_user_id: int | None = None,
) -> schemas.LeagueOut:
    out = schemas.LeagueOut.model_validate(league)
    out.is_doubles = bool(league.is_doubles)
    # A doubles league is a league of pairs, so "8 players" would be a lie
    # about its size — it has four teams. Both members hold a membership row.
    out.member_count = (
        len({m.pair_id for m in league.memberships if m.pair_id})
        if league.is_doubles
        else len(league.memberships)
    )
    out.is_open = bool(league.is_open)
    out.best_of = league.best_of or 3
    out.round_length_days = league.round_length_days or 7
    out.level_min = league.level_min if league.level_min is not None else models.RATING_MIN
    out.level_max = league.level_max if league.level_max is not None else models.RATING_MAX
    # Who opened it. A closed account is anonymised rather than deleted, so
    # this can legitimately be empty and the card leaves the clause out.
    out.creator_name = (league.creator.name if league.creator else "") or ""

    if db is not None and current_user_id is not None:
        matches = (
            db.query(models.Match)
            .filter(
                models.Match.league_id == league.id,
                models.Match.status == models.MatchStatus.completed,
            )
            .all()
        )
        standing = _compute_my_standing(league, current_user_id, matches)
        if standing:
            out.my_rank, out.my_members_total, out.my_wins, out.my_losses, out.my_win_rate = standing

            current_round = _current_round_number(league.schedule_started_at, league.round_length_days or 7)
            if current_round and current_round > 1:
                prior_matches = [m for m in matches if (m.round_number or 0) < current_round]
                prior_standing = _compute_my_standing(league, current_user_id, prior_matches)
                if prior_standing:
                    out.my_rank_trend = prior_standing[0] - out.my_rank

        out.my_next_match = _compute_my_next_match(db, league, current_user_id)

    return out


@router.get("/", response_model=list[schemas.LeagueOut])
def list_leagues(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _auto_confirm_overdue(db)
    leagues = (
        db.query(models.League)
        .options(
            joinedload(models.League.sport),
            joinedload(models.League.memberships),
            joinedload(models.League.creator),
        )
        .order_by(models.League.created_at.desc())
        .all()
    )
    return [_to_league_out(l) for l in leagues]


def _lens(user_id: int, pair_id: int | None):
    """My matches, or — when a pair is chosen — that pair's alone. The pair
    switcher is a lens, and these three lists are what a player checks to see
    what is waiting for them."""
    pair_filter = in_pair(pair_id)
    return match_mine(user_id) if pair_filter is None else pair_filter


@router.get("/mine", response_model=list[schemas.LeagueOut])
def list_my_leagues(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
    pair_id: int | None = None,
):
    _auto_confirm_overdue(db)
    leagues = (
        db.query(models.League)
        .join(models.LeagueMembership)
        .options(
            joinedload(models.League.sport),
            joinedload(models.League.memberships),
            joinedload(models.League.creator),
        )
        # A doubles league is joined by a pair, and the membership row names
        # it — so the lens reaches the leagues list as well as the matches.
        .filter(
            models.LeagueMembership.user_id == current_user.id,
            *([models.LeagueMembership.pair_id == pair_id] if pair_id else []),
        )
        .order_by(models.League.created_at.desc())
        .all()
    )
    return [_to_league_out(l, db, current_user.id) for l in leagues]


@router.get("/mine/next-matches", response_model=list[schemas.NextMatchEntry])
def my_next_matches(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
    pair_id: int | None = None,
):
    _auto_confirm_overdue(db)
    my_leagues = (
        db.query(models.League)
        .join(models.LeagueMembership)
        .filter(models.LeagueMembership.user_id == current_user.id)
        .all()
    )

    entries = []
    for league in my_leagues:
        my_match_filter = _lens(current_user.id, pair_id)
        # A match whose round has closed shouldn't hold the league's slot on
        # the home screen — it would hide a live one behind it. It is still
        # returned when there is nothing live, because this feed also carries
        # the "waiting for your confirmation" rows, and those can't vanish
        # just because a round ended; the carousel filters them out itself.
        def _live(candidates):
            for candidate in candidates:
                ends_at = _round_ends_at(league, candidate.round_number)
                if ends_at is None or ends_at >= datetime.utcnow():
                    return candidate
            return candidates[0] if candidates else None

        match = _live(
            db.query(models.Match)
            .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
            .filter(
                models.Match.league_id == league.id,
                models.Match.status == models.MatchStatus.pending_confirmation,
                my_match_filter,
            )
            .order_by(models.Match.created_at.asc())
            .all()
        )
        if not match:
            match = _live(
                db.query(models.Match)
                .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
                .filter(
                    models.Match.league_id == league.id,
                    models.Match.status == models.MatchStatus.pending,
                    my_match_filter,
                )
                .order_by(models.Match.created_at.asc())
                .all()
            )
        if not match:
            match = (
                db.query(models.Match)
                .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
                .filter(
                    models.Match.league_id == league.id,
                    models.Match.status == models.MatchStatus.completed,
                    my_match_filter,
                )
                .order_by(models.Match.round_number.desc(), models.Match.played_at.desc())
                .first()
            )
        if match:
            entries.append(
                schemas.NextMatchEntry(
                    kind=models.MatchKind.league,
                    sport_id=league.sport_id,
                    league_id=league.id,
                    league_name=league.name,
                    schedule_started_at=league.schedule_started_at,
                    best_of=league.best_of or 3,
                    match=match,
                )
            )

    friendly_matches = (
        db.query(models.Match)
        .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
        .filter(
            models.Match.kind == models.MatchKind.friendly,
            models.Match.invite_status != models.FriendlyInviteStatus.declined,
            models.Match.status != models.MatchStatus.completed,
            _lens(current_user.id, pair_id),
        )
        .order_by(models.Match.created_at.desc())
        .all()
    )
    for match in friendly_matches:
        entries.append(
            schemas.NextMatchEntry(
                kind=models.MatchKind.friendly,
                sport_id=match.sport_id,
                best_of=3,
                invite_status=match.invite_status,
                match=match,
            )
        )

    return entries


def _round_ends_at(league: models.League, round_number: int | None) -> datetime | None:
    if not league or not league.schedule_started_at or not round_number:
        return None
    first_end = _week_end_saturday(league.schedule_started_at)
    return first_end + timedelta(days=(league.round_length_days or 7) * (round_number - 1))


def _round_starts_at(league: models.League, round_number: int | None) -> datetime | None:
    """When a round opens: the moment the one before it closed. Round 1 opens
    when the schedule does.

    Needed because every round in a league ends on a Saturday — rounds are
    whole weeks — so "ends Sat" is true of all of them and says nothing about
    which one is actually being played now."""
    if not league or not league.schedule_started_at or not round_number:
        return None
    if round_number <= 1:
        return league.schedule_started_at
    return _round_ends_at(league, round_number - 1)


def _classify_open_item(match: models.Match, user_id: int, round_over: bool = False) -> str | None:
    """Which of needsyou112a.md's four tile types (or None) a match is for
    this viewer. Mirrors matchUtils.js's matchScheduleState/getActionCandidates
    but fixes the bug those had: after a dispute, corrected_by (not
    reported_by) is the one actually waiting on a response.

    "waiting" covers everything the viewer has already done and is waiting on
    the opponent for — a reported score, a correction, a proposed time. Those
    used to classify as None, which is why a match in flight could vanish from
    every list the moment its own player acted on it."""
    if match.status == models.MatchStatus.pending_confirmation:
        if match.corrected_sets is not None:
            return "waiting" if match.corrected_by == user_id else "confirm"
        return "waiting" if match.reported_by == user_id else "confirm"

    if match.status == models.MatchStatus.pending:
        # A friendly whose invitation was declined or withdrawn is over, and
        # nothing about it is anyone's to do. Checked before the time fields
        # below so a stale scheduled_at on a dead invitation can't bring it
        # back as open work.
        if (
            match.kind == models.MatchKind.friendly
            and match.invite_status == models.FriendlyInviteStatus.declined
        ):
            return None
        if (
            match.kind == models.MatchKind.friendly
            and match.invite_status == models.FriendlyInviteStatus.pending
            and match.player1_id == user_id
        ):
            # An invitation this viewer sent and nobody has answered. It used to
            # classify as nothing at all, so the only trace of it was a dimmed
            # card on the home screen — there was nowhere to go and cancel it.
            return "waiting"
        if not match.scheduled_at:
            # No time was ever agreed. While the round is open that is the
            # schedule flow's business, not a to-do; once it closes, the only
            # thing left to say about the match is what happened (or didn't).
            return "report" if round_over else None
        if not match.schedule_confirmed:
            return "proposed" if match.scheduled_by != user_id else "waiting"
        return "report" if match.scheduled_at <= datetime.utcnow() else None

    return None


def _hypothetical_scores(match: models.Match) -> tuple[int, int]:
    sets = match.corrected_sets if match.corrected_sets is not None else match.sets
    if not sets:
        return match.player1_score or 0, match.player2_score or 0
    p1 = sum(1 for s in sets if s["player1_games"] > s["player2_games"])
    p2 = sum(1 for s in sets if s["player2_games"] > s["player1_games"])
    return p1, p2


def _rank_impact(db: Session, league: models.League, match: models.Match, user_id: int):
    """old_rank/new_rank/members_total for a pending_confirmation match — lets
    the "what needs you" screen show "CONFIRMING DROPS YOU #3 -> #4" without
    the viewer having to open the match to find out."""
    completed = (
        db.query(models.Match)
        .filter(models.Match.league_id == league.id, models.Match.status == models.MatchStatus.completed)
        .all()
    )
    old_standing = _compute_my_standing(league, user_id, completed)
    p1_score, p2_score = _hypothetical_scores(match)
    hypothetical = SimpleNamespace(
        player1_id=match.player1_id, player2_id=match.player2_id, player1_score=p1_score, player2_score=p2_score
    )
    new_standing = _compute_my_standing(league, user_id, [*completed, hypothetical])
    old_rank = old_standing[0] if old_standing else None
    new_rank = new_standing[0] if new_standing else None
    members_total = new_standing[1] if new_standing else (old_standing[1] if old_standing else None)
    return old_rank, new_rank, members_total


# --- Invitations to one named player, sent inside the app ------------------
#
# These three sit above the /{league_id} routes on purpose: "invitations" is
# not an integer, and a path that reaches /{league_id} first answers 422.


def _entrant_count(league: models.League) -> int:
    rows = league.memberships
    if league.is_doubles:
        return len({r.pair_id for r in rows if r.pair_id})
    return len(rows)


def _invitation_out(invite: models.LeagueInvite) -> schemas.LeagueInvitationOut:
    league = invite.league
    return schemas.LeagueInvitationOut(
        id=invite.id,
        league_id=league.id,
        league_name=league.name,
        sport_id=league.sport_id,
        sport_name=league.sport.name if league.sport else "",
        is_doubles=bool(league.is_doubles),
        inviter_name=invite.inviter.name if invite.inviter else "",
        members=_entrant_count(league),
        capacity=league.capacity,
        level_min=league.level_min,
        level_max=league.level_max,
        created_at=invite.created_at,
    )


@router.get("/mine/invitations", response_model=list[schemas.LeagueInvitationOut])
def my_league_invitations(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """League invitations waiting for this player's answer."""
    invites = (
        db.query(models.LeagueInvite)
        .options(
            joinedload(models.LeagueInvite.league).joinedload(models.League.sport),
            joinedload(models.LeagueInvite.league).joinedload(models.League.memberships),
            joinedload(models.LeagueInvite.inviter),
        )
        .filter(
            models.LeagueInvite.user_id == current_user.id,
            models.LeagueInvite.status == "pending",
        )
        .order_by(models.LeagueInvite.created_at.desc())
        .all()
    )
    out = []
    for invite in invites:
        if not invite.league:
            continue
        # Already in, by a link or by someone else's doing: the invitation has
        # been answered by events, so it stops asking.
        if any(m.user_id == current_user.id for m in invite.league.memberships):
            invite.status = "accepted"
            invite.responded_at = datetime.utcnow()
            continue
        out.append(_invitation_out(invite))
    db.commit()
    return out


def _load_invitation(db: Session, invite_id: int, user_id: int) -> models.LeagueInvite:
    invite = (
        db.query(models.LeagueInvite)
        .options(joinedload(models.LeagueInvite.league))
        .filter(models.LeagueInvite.id == invite_id)
        .first()
    )
    if not invite or invite.user_id != user_id or not invite.league:
        raise HTTPException(status_code=404, detail="ההזמנה לא נמצאה")
    if invite.status != "pending":
        raise HTTPException(status_code=400, detail="ההזמנה כבר טופלה")
    return invite


@router.post("/invitations/{invite_id}/accept", response_model=schemas.LeagueOut)
def accept_league_invitation(
    invite_id: int,
    payload: schemas.JoinLeagueRequest = schemas.JoinLeagueRequest(),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Being named in the invitation is the authorisation; capacity, the level
    range and needing a pair are still checked where they always were."""
    invite = _load_invitation(db, invite_id, current_user.id)
    out = _join_league_core(db, invite.league, current_user, payload.pair_id, invited=True)
    invite.status = "accepted"
    invite.responded_at = datetime.utcnow()
    notify_user(
        db,
        invite.invited_by,
        "{name} הצטרף/ה לליגה".replace("{name}", current_user.name),
        invite.league.name,
        url=f"/leagues/{invite.league_id}",
        type="member_joined",
        actor_name=current_user.name,
        league_id=invite.league_id,
        body_en=invite.league.name,
        title_en=f"{current_user.name} joined the league",
    )
    db.commit()
    return out


@router.post("/invitations/{invite_id}/decline", status_code=204)
def decline_league_invitation(
    invite_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    invite = _load_invitation(db, invite_id, current_user.id)
    invite.status = "declined"
    invite.responded_at = datetime.utcnow()
    db.commit()


@router.get("/mine/open-items", response_model=schemas.OpenItemsOut)
def my_open_items(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
    pair_id: int | None = None,
):
    """Everything the viewer can act on right now, one server-sorted list —
    see needsyou112a.md. Feeds both the tab-bar action button (1 item ->
    jump straight to it, 2+ -> this list) and the NEEDS YOU screen itself."""
    _auto_confirm_overdue(db)
    my_leagues = (
        db.query(models.League)
        .join(models.LeagueMembership)
        .options(joinedload(models.League.memberships))
        .filter(models.LeagueMembership.user_id == current_user.id)
        .all()
    )

    items = []
    for league in my_leagues:
        my_match_filter = _lens(current_user.id, pair_id)
        matches = (
            db.query(models.Match)
            .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
            .filter(
                models.Match.league_id == league.id,
                models.Match.status.in_([models.MatchStatus.pending, models.MatchStatus.pending_confirmation]),
                my_match_filter,
            )
            .all()
        )
        for match in matches:
            round_ends_at = _round_ends_at(league, match.round_number)
            item_type = _classify_open_item(
                match,
                current_user.id,
                round_over=round_ends_at is not None and round_ends_at < datetime.utcnow(),
            )
            if not item_type:
                continue
            old_rank = new_rank = members_total = None
            if item_type == "confirm":
                old_rank, new_rank, members_total = _rank_impact(db, league, match, current_user.id)
            items.append(
                schemas.OpenItemOut(
                    type=item_type,
                    kind=models.MatchKind.league,
                    sport_id=league.sport_id,
                    league_id=league.id,
                    league_name=league.name,
                    schedule_started_at=league.schedule_started_at,
                    round_length_days=league.round_length_days or 7,
                    best_of=league.best_of or 3,
                    old_rank=old_rank,
                    new_rank=new_rank,
                    members_total=members_total,
                    match=match,
                )
            )

    friendly_matches = (
        db.query(models.Match)
        .options(joinedload(models.Match.player1), joinedload(models.Match.player2))
        .filter(
            models.Match.kind == models.MatchKind.friendly,
            models.Match.status.in_([models.MatchStatus.pending, models.MatchStatus.pending_confirmation]),
            _lens(current_user.id, pair_id),
        )
        .all()
    )
    for match in friendly_matches:
        item_type = _classify_open_item(match, current_user.id)
        if not item_type:
            continue
        items.append(
            schemas.OpenItemOut(
                type=item_type,
                kind=models.MatchKind.friendly,
                sport_id=match.sport_id,
                best_of=3,
                match=match,
            )
        )

    type_priority = {"confirm": 0, "report": 1, "proposed": 2, "waiting": 3}

    def sort_key(item: schemas.OpenItemOut):
        m = item.match
        if item.type in ("confirm", "waiting"):
            urgency = m.auto_confirm_at or datetime.max
        elif item.type == "proposed":
            urgency = m.scheduled_at or datetime.max
        else:
            urgency = m.scheduled_at or datetime.max
        return type_priority[item.type], urgency

    items.sort(key=sort_key)

    my_match_filter = _lens(current_user.id, pair_id)
    scheduled_count = (
        db.query(models.Match)
        .filter(
            models.Match.status == models.MatchStatus.pending,
            models.Match.schedule_confirmed.is_(True),
            models.Match.scheduled_at > datetime.utcnow(),
            my_match_filter,
        )
        .count()
    )

    return schemas.OpenItemsOut(items=items, scheduled_count=scheduled_count)


@router.get("/open", response_model=list[schemas.OpenLeagueOut])
def list_open_leagues(
    sport_id: int,
    lat: float | None = None,
    lng: float | None = None,
    ntrp_min: float | None = None,
    ntrp_max: float | None = None,
    pair_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Public leagues for a sport, ranked for "which one should I join" —
    see joinpublicleague110.md section 1. fit/distance/spots-remaining sort,
    full leagues always last, at most one BEST_FIT (needs a real rating —
    never fabricated for an unrated viewer)."""
    _auto_confirm_overdue(db)
    member_league_ids = {
        m.league_id
        for m in db.query(models.LeagueMembership).filter(models.LeagueMembership.user_id == current_user.id).all()
    }
    leagues = (
        db.query(models.League)
        .options(joinedload(models.League.sport), joinedload(models.League.memberships))
        .filter(
            models.League.sport_id == sport_id,
            models.League.is_open.is_(True),
            models.League.id.notin_(member_league_ids) if member_league_ids else True,
        )
        .all()
    )

    my_rating = get_rating(db, current_user.id, sport_id)
    my_level = round_to_half(my_rating.level) if my_rating else None
    # A doubles league is entered by the pair, so it is judged by the pair's
    # number; a singles one by the player's. Both are worked out once here.
    pair_level = _entrant_level(db, current_user.id, sport_id, pair_id, True)

    rows = []
    for league in leagues:
        entrant_level = pair_level if league.is_doubles else my_level
        level_min = league.level_min if league.level_min is not None else models.RATING_MIN
        level_max = league.level_max if league.level_max is not None else models.RATING_MAX
        if ntrp_min is not None and level_max < ntrp_min:
            continue
        if ntrp_max is not None and level_min > ntrp_max:
            continue

        joined = len(league.memberships)
        is_full = league.capacity is not None and joined >= league.capacity
        distance_km = (
            round(_haversine_km(lat, lng, league.lat, league.lng), 1)
            if lat is not None and lng is not None and league.lat is not None and league.lng is not None
            else None
        )
        level_fit = (
            abs(entrant_level - (level_min + level_max) / 2) if entrant_level is not None else None
        )
        out_of_level = entrant_level is not None and not (level_min <= entrant_level <= level_max)
        spots_remaining = (league.capacity - joined) if league.capacity is not None else 10_000

        rows.append(
            {
                "league": league,
                "level_min": level_min,
                "level_max": level_max,
                "joined": joined,
                "is_full": is_full,
                "distance_km": distance_km,
                "level_fit": level_fit,
                "out_of_level": out_of_level,
                "spots_remaining": spots_remaining,
            }
        )

    def sort_key(row):
        # Leagues this player could actually join come first, then the ones
        # out of their range, then the full ones. Still all there.
        return (
            row["is_full"],
            row["out_of_level"],
            row["level_fit"] if row["level_fit"] is not None else 999,
            row["distance_km"] if row["distance_km"] is not None else 999_999,
            -row["spots_remaining"],
        )

    rows.sort(key=sort_key)

    best_fit_id = None
    if my_level is not None:
        # Never recommend one they cannot join.
        eligible = [r for r in rows if not r["is_full"] and not r["out_of_level"]]
        if eligible:
            best_fit_id = eligible[0]["league"].id

    return [
        schemas.OpenLeagueOut(
            id=row["league"].id,
            name=row["league"].name,
            location_name=row["league"].location_name,
            distance_km=row["distance_km"],
            rounds=row["league"].planned_rounds,
            round_length_days=row["league"].round_length_days or 7,
            level_min=row["level_min"],
            level_max=row["level_max"],
            joined=row["joined"],
            capacity=row["league"].capacity,
            starts_at=row["league"].starts_at,
            is_full=row["is_full"],
            best_fit=row["league"].id == best_fit_id,
            out_of_level=row["out_of_level"],
            my_level=my_level,
        )
        for row in rows
    ]


@router.post("/", response_model=schemas.LeagueOut)
def create_league(
    league_in: schemas.LeagueCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    sport = db.query(models.Sport).filter(models.Sport.id == league_in.sport_id).first()
    if not sport:
        raise HTTPException(status_code=404, detail="Sport not found")

    if league_in.is_open and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="רק המנהל יכול ליצור ליגה פתוחה")

    if not get_rating(db, current_user.id, league_in.sport_id):
        raise HTTPException(status_code=400, detail="צריך למלא שאלון דירוג לענף הזה לפני יצירת ליגה")

    _validate_rules(league_in.best_of, league_in.round_length_days)
    _validate_level_range(league_in.level_min, league_in.level_max)
    _validate_capacity(league_in.capacity)
    _validate_planned_rounds(league_in.planned_rounds)

    league = models.League(
        name=league_in.name,
        description=league_in.description,
        sport_id=league_in.sport_id,
        created_by=current_user.id,
        is_open=league_in.is_open,
        best_of=league_in.best_of or 3,
        round_length_days=league_in.round_length_days or 7,
        level_min=league_in.level_min if league_in.level_min is not None else models.RATING_MIN,
        level_max=league_in.level_max if league_in.level_max is not None else models.RATING_MAX,
        capacity=league_in.capacity,
        starts_at=league_in.starts_at,
        location_name=league_in.location_name,
        lat=league_in.lat,
        lng=league_in.lng,
        planned_rounds=league_in.planned_rounds,
        is_doubles=(
            league_in.is_doubles
            if league_in.is_doubles is not None
            else sport.plays_in_pairs
        ),
    )
    db.add(league)
    db.commit()
    db.refresh(league)

    # A private league is a friends group the creator obviously plays in
    # too, so they join it like anyone else would. An open league is the
    # admin curating something for other people to join and play — not a
    # personal signup, so it starts empty instead of auto-seating them.
    # A doubles league cannot seat its creator on its own: they have to say
    # which of their pairs is entering, which is what joining it does.
    if not league_in.is_open and not league.is_doubles:
        membership = models.LeagueMembership(league_id=league.id, user_id=current_user.id)
        db.add(membership)
        db.commit()
        db.refresh(league)

    return _to_league_out(league)


def _get_league_or_404(db: Session, league_id: int) -> models.League:
    league = (
        db.query(models.League)
        .options(joinedload(models.League.sport), joinedload(models.League.memberships))
        .filter(models.League.id == league_id)
        .first()
    )
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    return league


@router.patch("/{league_id}/rules", response_model=schemas.LeagueOut)
def update_league_rules(
    league_id: int,
    rules_in: schemas.LeagueRulesUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)
    if league.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="רק יוצר הליגה יכול לשנות את חוקי הליגה")

    _validate_rules(rules_in.best_of, rules_in.round_length_days)
    _validate_level_range(rules_in.level_min, rules_in.level_max)
    if not rules_in.clear_capacity:
        _validate_capacity(rules_in.capacity, len(league.memberships))
    if not rules_in.clear_planned_rounds:
        _validate_planned_rounds(rules_in.planned_rounds)

    if rules_in.best_of is not None:
        league.best_of = rules_in.best_of
    if rules_in.round_length_days is not None:
        league.round_length_days = rules_in.round_length_days
    if rules_in.level_min is not None:
        league.level_min = rules_in.level_min
    if rules_in.level_max is not None:
        league.level_max = rules_in.level_max
    if rules_in.clear_capacity:
        league.capacity = None
    elif rules_in.capacity is not None:
        league.capacity = rules_in.capacity
    if rules_in.clear_starts_at:
        league.starts_at = None
    elif rules_in.starts_at is not None:
        league.starts_at = rules_in.starts_at
        # Every round is measured from schedule_started_at, so a league that
        # already has a schedule has to move its anchor too — otherwise the
        # new opening day is a label and the weeks stay where they were. Times
        # two players already agreed on are left alone: those are arrangements
        # between them, not something a date change should quietly rewrite.
        if league.schedule_started_at is not None:
            league.schedule_started_at = rules_in.starts_at
    if rules_in.location_name is not None:
        league.location_name = rules_in.location_name
    if rules_in.lat is not None:
        league.lat = rules_in.lat
    if rules_in.lng is not None:
        league.lng = rules_in.lng
    if rules_in.clear_planned_rounds:
        league.planned_rounds = None
    elif rules_in.planned_rounds is not None:
        league.planned_rounds = rules_in.planned_rounds

    db.commit()
    db.refresh(league)
    return _to_league_out(league, db, current_user.id)


@router.get("/{league_id}", response_model=schemas.LeagueOut)
def get_league(
    league_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return _to_league_out(_get_league_or_404(db, league_id))


# 154b: one cell per half-step across the league's own level range, zero
# counts included so the range reads as continuous. A range wider than seven
# half-steps (the whole 1.0-7.0 scale is thirteen) is folded into pairs so the
# strip never grows past seven columns.
MAX_LEVEL_BUCKETS = 7


def _level_buckets(level_min: float, level_max: float, levels: list[float | None]) -> list[schemas.LevelBucketOut]:
    steps = []
    step = round_to_half(level_min)
    while step <= level_max + 1e-9:
        steps.append(round(step, 1))
        step += 0.5
    if not steps:
        steps = [round_to_half(level_min)]

    group_size = 1 if len(steps) <= MAX_LEVEL_BUCKETS else 2
    groups = [steps[i : i + group_size] for i in range(0, len(steps), group_size)]
    counts = [0] * len(groups)

    for level in levels:
        if level is None:
            continue
        # Clamp: a member can sit outside the range (their rating moved after
        # they joined, or the owner narrowed the range since).
        nearest = min(range(len(steps)), key=lambda i: abs(steps[i] - level))
        counts[nearest // group_size] += 1

    return [
        schemas.LevelBucketOut(level=group[0], count=count) for group, count in zip(groups, counts)
    ]


def _league_weeks(league: models.League) -> int | None:
    """How long the season runs, in weeks — rounds x round length."""
    if not league.planned_rounds:
        return None
    days = league.planned_rounds * (league.round_length_days or 7)
    return max(1, round(days / 7))


@router.get("/{league_id}/preview", response_model=schemas.LeaguePreviewOut)
def preview_league(
    league_id: int,
    lat: float | None = None,
    lng: float | None = None,
    pair_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The "before you join" gate — see joinpublicleague110.md section 2 and
    leaguerosterbeforejoin154b.md. The only question a player actually has
    at this point is who is already in, so the payload is the roster (in
    join order) plus one cell per half-step of the league's level range."""
    league = _get_league_or_404(db, league_id)
    level_min = league.level_min if league.level_min is not None else models.RATING_MIN
    level_max = league.level_max if league.level_max is not None else models.RATING_MAX
    # Entrants, not people: a doubles league of four pairs is four, the same
    # count its own screens and its capacity check use.
    joined = (
        len({m.pair_id for m in league.memberships if m.pair_id})
        if league.is_doubles
        else len(league.memberships)
    )
    is_member = any(m.user_id == current_user.id for m in league.memberships)

    distance_km = (
        round(_haversine_km(lat, lng, league.lat, league.lng), 1)
        if lat is not None and lng is not None and league.lat is not None and league.lng is not None
        else None
    )

    my_rating = get_rating(db, current_user.id, league.sport_id)
    # What the range is measured against: the pair in a doubles league, the
    # player in a singles one.
    my_level = _entrant_level(
        db, current_user.id, league.sport_id, pair_id, bool(league.is_doubles)
    )
    if my_level is None and not league.is_doubles:
        my_level = round_to_half(my_rating.level) if my_rating else None

    ratings_by_user = {
        r.user_id: r
        for r in db.query(models.PlayerRating).filter(
            models.PlayerRating.sport_id == league.sport_id,
            models.PlayerRating.user_id.in_([m.user_id for m in league.memberships]),
        )
    }

    # Join order, not level or name — nobody has a league history to rank by
    # before round 1. joined_at is nullable on rows that predate the column,
    # and those memberships are by definition the oldest ones.
    members = sorted(league.memberships, key=lambda m: m.joined_at or datetime.min)
    players = []
    for m in members:
        rating = ratings_by_user.get(m.user_id)
        players.append(
            schemas.LeaguePreviewPlayerOut(
                id=m.user_id,
                display_name=m.user.name,
                level=round_to_half(rating.level) if rating else None,
                provisional=rating.provisional if rating else True,
                joined_at=m.joined_at,
            )
        )

    return schemas.LeaguePreviewOut(
        id=league.id,
        name=league.name,
        is_open=bool(league.is_open),
        sport_id=league.sport_id,
        sport_name=league.sport.name,
        location_name=league.location_name,
        distance_km=distance_km,
        starts_at=league.starts_at,
        rounds=league.planned_rounds,
        weeks=_league_weeks(league),
        round_length_days=league.round_length_days or 7,
        best_of=league.best_of or 3,
        joined=joined,
        capacity=league.capacity,
        level_min=level_min,
        level_max=level_max,
        players=players,
        level_buckets=_level_buckets(level_min, level_max, [p.level for p in players]),
        is_member=is_member,
        is_doubles=bool(league.is_doubles),
        # Only a public league gates on the level range at all; a private one
        # is joined by invitation and the range is just a description.
        out_of_level=bool(
            league.is_open
            and my_level is not None
            and not (level_min <= my_level <= level_max)
        ),
        my_level=my_level,
        # So the screen can say whose level it just named.
        my_level_is_pair=bool(league.is_doubles and my_level is not None),
    )


def pair_display_name(pair: models.Pair) -> str:
    """How a pair is printed in a table: surnames if we can tell them apart,
    first names if we cannot. "Ben Yossef/Cohen"."""

    def short(user) -> str:
        name = (user.name or "").strip()
        parts = name.split()
        return parts[-1] if len(parts) > 1 else name

    a, b = short(pair.player_a), short(pair.player_b)
    return f"{a}/{b}" if a != b else f"{pair.player_a.name}/{pair.player_b.name}"


def _load_active_pair(db: Session, pair_id: int, user_id: int, sport_id: int) -> models.Pair:
    pair = (
        db.query(models.Pair)
        .options(joinedload(models.Pair.player_a), joinedload(models.Pair.player_b))
        .filter(models.Pair.id == pair_id)
        .first()
    )
    if not pair or user_id not in pair.member_ids:
        raise HTTPException(status_code=404, detail="הצמד לא נמצא")
    if pair.status != models.PairStatus.active:
        raise HTTPException(status_code=400, detail="הצמד עוד לא אושר על ידי שני השחקנים")
    if pair.sport_id != sport_id:
        raise HTTPException(status_code=400, detail="הצמד הזה שייך לענף אחר")
    return pair


def _join_league_core(
    db: Session,
    league: models.League,
    current_user: models.User,
    pair_id: int | None = None,
    invited: bool = False,
) -> schemas.LeagueOut:
    if league.is_doubles and pair_id is None:
        raise HTTPException(status_code=400, detail="צריך לבחור צמד כדי להצטרף לליגת זוגות")
    if not league.is_doubles and pair_id is not None:
        raise HTTPException(status_code=400, detail="הליגה הזו היא ליגת יחידים")

    pair = _load_active_pair(db, pair_id, current_user.id, league.sport_id) if pair_id else None

    existing = (
        db.query(models.LeagueMembership)
        .filter(
            models.LeagueMembership.league_id == league.id,
            models.LeagueMembership.user_id == current_user.id,
        )
        .first()
    )
    if existing:
        # Already in with this very pair: nothing to do. Already in with a
        # different one: say so, rather than silently leaving them where they
        # are and looking like it worked.
        if pair and existing.pair_id != pair.id:
            raise HTTPException(
                status_code=400, detail="אתה כבר בליגה הזו עם צמד אחר"
            )
        return _to_league_out(league)

    # A private league is entered through its invite link, which is a separate
    # endpoint: by the time anything reaches here the token has been checked,
    # and `invited` says so. Joining a private league any other way — guessing
    # the id and posting to /join — is what this refuses.
    if not league.is_open and not invited:
        raise HTTPException(status_code=403, detail="לליגה הזו נכנסים דרך קישור הזמנה")

    # Lock the league row for the capacity check + insert so two joins
    # racing for the last open spot can't both pass the check before either
    # commits (a no-op on SQLite, which serializes writes anyway; it matters
    # on Postgres). Count fresh from the membership table rather than
    # league.memberships, which may be a stale cached collection.
    db.query(models.League).filter(models.League.id == league.id).with_for_update().first()
    rows = (
        db.query(models.LeagueMembership).filter(models.LeagueMembership.league_id == league.id).all()
    )
    # Capacity counts entrants, and in a doubles league an entrant is a pair.
    member_count = len({r.pair_id for r in rows if r.pair_id}) if league.is_doubles else len(rows)
    if league.capacity is not None and member_count >= league.capacity:
        raise HTTPException(status_code=403, detail="הליגה מלאה")

    rating = get_rating(db, current_user.id, league.sport_id)
    if not rating:
        raise HTTPException(status_code=400, detail="צריך למלא שאלון דירוג לענף הזה לפני ההצטרפות")
    if pair and pair.level is None:
        raise HTTPException(
            status_code=400,
            detail="שני השחקנים בצמד צריכים למלא את שאלון הרמה לפני ההצטרפות לליגה",
        )
    # A private league is joined by a personal invite (link or code), not by
    # matching a level range — that range only means anything for a public
    # league listing itself for strangers to browse and pick a fit from.
    if league.is_open:
        level_min = league.level_min if league.level_min is not None else models.RATING_MIN
        level_max = league.level_max if league.level_max is not None else models.RATING_MAX
        # In a doubles league the entrant is the pair, so it is the pair's
        # rating that has to fit the range — a 3.0 may play in a 4.0 league
        # alongside a 5.0, because together they are a 4.0 team.
        level = round_to_half(pair.level if pair else rating.level)
        if not (level_min <= level <= level_max):
            detail = (
                "הדירוג של הצמד מחוץ לטווח הרמות של הליגה הזו"
                if pair
                else "הדירוג שלך מחוץ לטווח הרמות של הליגה הזו"
            )
            raise HTTPException(status_code=403, detail=detail)

    if pair:
        # Both members get a row, each naming the pair: the table still
        # answers "is this person in this league", which is what most of the
        # app asks, while the standings group by the pair.
        for uid in pair.member_ids:
            db.add(models.LeagueMembership(league_id=league.id, user_id=uid, pair_id=pair.id))
    else:
        db.add(models.LeagueMembership(league_id=league.id, user_id=current_user.id))
    db.commit()

    db.refresh(league)

    if league.created_by != current_user.id:
        notify_user(
            db,
            league.created_by,
            "חבר חדש הצטרף לליגה",
            f"{current_user.name} הצטרף/ה ל{league.name}",
            f"/leagues/{league.id}",
            type="member_joined",
            actor_name=current_user.name,
            league_id=league.id,
            title_en="A new member joined",
            body_en=f"{current_user.name} joined {league.name}",
        )

    return _to_league_out(league)


@router.post("/{league_id}/join", response_model=schemas.LeagueOut)
def join_league(
    league_id: int,
    join_in: schemas.JoinLeagueRequest = schemas.JoinLeagueRequest(),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)
    return _join_league_core(db, league, current_user, join_in.pair_id)


@router.post("/{league_id}/leave", status_code=204)
def leave_league(
    league_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)

    # The creator can leave (stop being a player) without giving up
    # ownership — created_by is untouched, so they keep managing/deleting
    # the league; that's separate from whether they're also a participant.
    membership = (
        db.query(models.LeagueMembership)
        .filter(
            models.LeagueMembership.league_id == league_id,
            models.LeagueMembership.user_id == current_user.id,
        )
        .first()
    )
    if not membership:
        raise HTTPException(status_code=400, detail="אינך חבר בליגה הזו")

    db.query(models.Match).filter(
        models.Match.league_id == league_id,
        models.Match.status == models.MatchStatus.pending,
        match_mine(current_user.id),
    ).delete()

    db.delete(membership)
    db.commit()


@router.delete("/{league_id}", status_code=204)
def delete_league(
    league_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)
    if league.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="רק יוצר הליגה יכול למחוק אותה")

    match_ids = [
        m.id for m in db.query(models.Match.id).filter(models.Match.league_id == league_id).all()
    ]
    # Five tables point at matches.id. This delete only ever worked in
    # development, where SQLite wasn't enforcing them; on Postgres a league
    # whose matches had a time proposal or a notification could not be
    # deleted at all. See match_cleanup.
    purge_match_references(db, match_ids)
    db.query(models.Match).filter(models.Match.league_id == league_id).delete()
    db.query(models.LeagueMembership).filter(models.LeagueMembership.league_id == league_id).delete()
    # Notifications reference the league directly as well as through its
    # matches — "a new member joined", "round 3 is open" — and those rows
    # outlive the matches. Without this the league row itself can't go.
    db.query(models.Notification).filter(models.Notification.league_id == league_id).delete(
        synchronize_session=False
    )
    db.delete(league)
    db.commit()


@router.get("/{league_id}/members", response_model=list[schemas.MemberOut])
def list_members(
    league_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)
    return [m.user for m in league.memberships]


def _empty_stats(league):
    return {
        m.user.id: {"user": m.user, "played": 0, "wins": 0, "losses": 0, "points": 0}
        for m in league.memberships
    }


def _accumulate_stats(stats, matches):
    for match in matches:
        # A finished match stays part of both players' standing even after
        # one of them leaves the league — leaving only drops future
        # scheduling, not history that already happened.
        for uid, user in ((match.player1_id, match.player1), (match.player2_id, match.player2)):
            if uid not in stats:
                stats[uid] = {"user": user, "played": 0, "wins": 0, "losses": 0, "points": 0}
        p1, p2 = stats[match.player1_id], stats[match.player2_id]
        p1["played"] += 1
        p2["played"] += 1
        winner_id = match_winner_id(match)
        if winner_id is None:
            continue
        if winner_id == match.player1_id:
            p1["wins"] += 1
            p1["points"] += 3
            p2["losses"] += 1
        else:
            p2["wins"] += 1
            p2["points"] += 3
            p1["losses"] += 1


def _pairs_in_league(db: Session, league: models.League) -> dict[int, models.Pair]:
    ids = {m.pair_id for m in league.memberships if m.pair_id}
    if not ids:
        return {}
    return {
        p.id: p
        for p in db.query(models.Pair)
        .options(joinedload(models.Pair.player_a), joinedload(models.Pair.player_b))
        .filter(models.Pair.id.in_(ids))
        .all()
    }


def _empty_pair_stats(pairs: dict[int, models.Pair]):
    return {
        pid: {"pair": pair, "played": 0, "wins": 0, "losses": 0, "points": 0}
        for pid, pair in pairs.items()
    }


def _accumulate_pair_stats(db: Session, stats, matches):
    """The doubles table, grouped by pair rather than by person. A finished
    match stays in the standings even after a pair dissolves, the same way a
    singles one survives a player leaving."""
    for match in matches:
        if not match.pair1_id or not match.pair2_id:
            continue
        for pid in (match.pair1_id, match.pair2_id):
            if pid not in stats:
                pair = (
                    db.query(models.Pair)
                    .options(joinedload(models.Pair.player_a), joinedload(models.Pair.player_b))
                    .filter(models.Pair.id == pid)
                    .first()
                )
                if not pair:
                    continue
                stats[pid] = {"pair": pair, "played": 0, "wins": 0, "losses": 0, "points": 0}
        if match.pair1_id not in stats or match.pair2_id not in stats:
            continue
        s1, s2 = stats[match.pair1_id], stats[match.pair2_id]
        s1["played"] += 1
        s2["played"] += 1
        winner_id = match_winner_id(match)
        if winner_id is None:
            continue
        # match_winner_id answers with a player id, and on a doubles match
        # that is the member named in player1_id/player2_id — so it says which
        # SIDE won, which is what the table needs.
        if winner_id == match.player1_id:
            s1["wins"] += 1
            s1["points"] += 3
            s2["losses"] += 1
        else:
            s2["wins"] += 1
            s2["points"] += 3
            s1["losses"] += 1


def _pair_standings(db: Session, league: models.League, completed, latest_round):
    pairs = _pairs_in_league(db, league)
    stats = _empty_pair_stats(pairs)
    _accumulate_pair_stats(db, stats, completed)
    rows = sorted(stats.values(), key=lambda r: (-r["points"], -r["wins"]))

    rank_delta: dict[int, int] = {}
    if latest_round is not None and latest_round >= 2:
        prev = [m for m in completed if m.round_number is None or m.round_number < latest_round]
        prev_stats = _empty_pair_stats(pairs)
        _accumulate_pair_stats(db, prev_stats, prev)
        prev_rows = sorted(prev_stats.values(), key=lambda r: (-r["points"], -r["wins"]))
        prev_rank = {r["pair"].id: i + 1 for i, r in enumerate(prev_rows)}
        now_rank = {r["pair"].id: i + 1 for i, r in enumerate(rows)}
        for pid, was in prev_rank.items():
            if pid in now_rank:
                rank_delta[pid] = was - now_rank[pid]

    out = []
    for row in rows:
        pair = row["pair"]
        out.append(
            schemas.StandingRow(
                side=schemas.StandingSideOut(
                    pair_id=pair.id,
                    name=pair_display_name(pair),
                    players=[
                        schemas.PairPlayerOut.model_validate(pair.player_a),
                        schemas.PairPlayerOut.model_validate(pair.player_b),
                    ],
                ),
                played=row["played"],
                wins=row["wins"],
                losses=row["losses"],
                points=row["points"],
                rank_delta=rank_delta.get(pair.id),
                level=round_to_half(pair.level) if pair.level is not None else None,
                provisional=pair.provisional,
            )
        )
    return out


@router.get("/{league_id}/standings", response_model=list[schemas.StandingRow])
def get_standings(
    league_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _auto_confirm_overdue(db)
    league = _get_league_or_404(db, league_id)

    all_matches = db.query(models.Match).filter(models.Match.league_id == league_id).all()
    existing_rounds = sorted({m.round_number for m in all_matches if m.round_number})
    latest_round = existing_rounds[-1] if existing_rounds else None
    # A result somebody has reported as invented is held out of the table
    # until an admin has looked at it. The match keeps its score — that is the
    # evidence — it simply does not move anybody up or down meanwhile.
    completed_matches = [
        m
        for m in all_matches
        if m.status == models.MatchStatus.completed and not m.under_review
    ]

    if league.is_doubles:
        return _pair_standings(db, league, completed_matches, latest_round)

    stats = _empty_stats(league)
    _accumulate_stats(stats, completed_matches)
    rows = sorted(stats.values(), key=lambda r: (-r["points"], -r["wins"]))

    rank_delta_by_user = {}
    if latest_round is not None and latest_round >= 2:
        prev_matches = [
            m for m in completed_matches if m.round_number is None or m.round_number < latest_round
        ]
        prev_stats = _empty_stats(league)
        _accumulate_stats(prev_stats, prev_matches)
        prev_rows = sorted(prev_stats.values(), key=lambda r: (-r["points"], -r["wins"]))
        prev_rank_by_user = {row["user"].id: idx + 1 for idx, row in enumerate(prev_rows)}
        current_rank_by_user = {row["user"].id: idx + 1 for idx, row in enumerate(rows)}
        for user_id, prev_rank in prev_rank_by_user.items():
            rank_delta_by_user[user_id] = prev_rank - current_rank_by_user[user_id]

    ratings_by_user = {
        r.user_id: r
        for r in db.query(models.PlayerRating)
        .filter(
            models.PlayerRating.sport_id == league.sport_id,
            models.PlayerRating.user_id.in_([m.user_id for m in league.memberships]),
        )
        .all()
    }

    for row in rows:
        row["rank_delta"] = rank_delta_by_user.get(row["user"].id)
        rating = ratings_by_user.get(row["user"].id)
        if rating:
            row["level"] = round_to_half(rating.level)
            row["provisional"] = rating.provisional

    return rows


# --- The way into a private league ---------------------------------------
#
# Replaces the six-character join code. Same shape as the pair invite links:
# a token nobody reads, inside a link that lands on a screen asking the
# question, so that the person opening it can sign in first if they have to.


def _live_invite_link(db: Session, league_id: int) -> models.LeagueInviteLink | None:
    return (
        db.query(models.LeagueInviteLink)
        .filter(
            models.LeagueInviteLink.league_id == league_id,
            models.LeagueInviteLink.revoked_at.is_(None),
        )
        .order_by(models.LeagueInviteLink.id.desc())
        .first()
    )


def _require_inviter(league: models.League, user: models.User) -> None:
    """Who may bring somebody in: the creator, any member, or an admin."""
    is_member = any(m.user_id == user.id for m in league.memberships)
    if league.created_by != user.id and not is_member and not user.is_admin:
        raise HTTPException(status_code=403, detail="רק חברי הליגה יכולים להזמין אליה")


@router.get(
    "/{league_id}/invite-candidates", response_model=list[schemas.LeagueInviteCandidateOut]
)
def league_invite_candidates(
    league_id: int,
    q: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Who is left to ask. Members are gone from the list, and anybody already
    asked comes through marked rather than hidden, so the inviter can see that
    they did it."""
    league = _get_league_or_404(db, league_id)
    _require_inviter(league, current_user)

    member_ids = {m.user_id for m in league.memberships}
    asked = {
        inv.user_id: inv.status
        for inv in db.query(models.LeagueInvite)
        .filter(models.LeagueInvite.league_id == league_id)
        .all()
    }

    query = db.query(models.User).filter(
        models.User.id != current_user.id,
        # A closed account is anonymised rather than removed, and a demo player
        # exists for one screenshot: neither is a person to invite.
        models.User.deleted_at.is_(None),
        models.User.is_demo.isnot(True),
    )
    text = q.strip()
    if text:
        query = query.filter(models.User.name.ilike(f"%{text}%"))
    hidden = blocked_ids(db, current_user.id)
    people = [
        u
        for u in query.order_by(models.User.name).limit(200).all()
        if u.id not in member_ids and u.id not in hidden
    ]

    ratings = {
        r.user_id: r
        for r in db.query(models.PlayerRating)
        .filter(
            models.PlayerRating.sport_id == league.sport_id,
            models.PlayerRating.user_id.in_([u.id for u in people]) if people else False,
        )
        .all()
    }

    out: list[schemas.LeagueInviteCandidateOut] = []
    for person in people:
        rating = ratings.get(person.id)
        out.append(
            schemas.LeagueInviteCandidateOut(
                user=schemas.MemberOut.model_validate(person),
                level=round_to_half(rating.level) if rating else None,
                rated=rating is not None,
                same_area=bool(person.area and current_user.area and person.area == current_user.area),
                invite_status=asked.get(person.id),
            )
        )
    # Somebody at this league's level, in this player's own area, is the most
    # likely answer to "who should I ask"; the rest keep their alphabetical
    # order underneath.
    def fits(candidate: schemas.LeagueInviteCandidateOut) -> bool:
        return (
            candidate.level is not None
            and league.level_min <= candidate.level <= league.level_max
        )

    out.sort(key=lambda c: (not fits(c), not c.same_area, c.user.name))
    return out[:60]


@router.post("/{league_id}/invites", status_code=201, response_model=schemas.MessageOut)
def invite_player_to_league(
    league_id: int,
    payload: schemas.LeagueInviteCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    league = _get_league_or_404(db, league_id)
    _require_inviter(league, current_user)
    if payload.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="אי אפשר להזמין את עצמך")
    if is_blocked(db, current_user.id, payload.user_id):
        raise HTTPException(status_code=403, detail="אי אפשר להזמין את השחקן הזה")

    person = (
        db.query(models.User)
        .filter(
            models.User.id == payload.user_id,
            models.User.deleted_at.is_(None),
            models.User.is_demo.isnot(True),
        )
        .first()
    )
    if not person:
        raise HTTPException(status_code=404, detail="השחקן לא נמצא")
    if any(m.user_id == person.id for m in league.memberships):
        raise HTTPException(status_code=400, detail="השחקן כבר בליגה")

    existing = (
        db.query(models.LeagueInvite)
        .filter(
            models.LeagueInvite.league_id == league_id,
            models.LeagueInvite.user_id == person.id,
            models.LeagueInvite.status == "pending",
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="כבר הזמנת את השחקן הזה")

    db.add(
        models.LeagueInvite(
            league_id=league_id,
            user_id=person.id,
            invited_by=current_user.id,
            status="pending",
        )
    )
    db.commit()
    notify_user(
        db,
        person.id,
        f"{current_user.name} הזמין/ה אותך לליגה",
        league.name,
        url="/invites",
        type="league_invite",
        actor_name=current_user.name,
        league_id=league_id,
        title_en=f"{current_user.name} invited you to a league",
        body_en=league.name,
    )
    return schemas.MessageOut(message="ההזמנה נשלחה")


@router.post("/{league_id}/invite-links", response_model=schemas.LeagueInviteLinkOut)
def create_league_invite_link(
    league_id: int,
    rotate: bool = False,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The league's live token, minting one if there is none. `rotate` retires
    the current one first, which is how a link that went to the wrong person
    is taken back."""
    league = _get_league_or_404(db, league_id)
    _require_inviter(league, current_user)

    existing = _live_invite_link(db, league_id)
    if existing and not rotate:
        return schemas.LeagueInviteLinkOut(token=existing.token)
    if existing:
        existing.revoked_at = datetime.utcnow()

    link = models.LeagueInviteLink(
        league_id=league_id, created_by=current_user.id, token=secrets.token_urlsafe(16)
    )
    db.add(link)
    db.commit()
    return schemas.LeagueInviteLinkOut(token=link.token)


def _load_invite_link(db: Session, token: str) -> models.LeagueInviteLink:
    link = (
        db.query(models.LeagueInviteLink)
        .options(joinedload(models.LeagueInviteLink.league))
        .filter(models.LeagueInviteLink.token == token)
        .first()
    )
    if not link or not link.league:
        raise HTTPException(status_code=404, detail="קישור ההזמנה לא תקין")
    return link


@router.get("/invite-links/{token}", response_model=schemas.LeagueInviteLinkInfoOut)
def describe_league_invite_link(
    token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Read the link without spending it, so the screen can say what it is
    looking at before anybody joins anything."""
    link = _load_invite_link(db, token)
    league = link.league
    joined = (
        len({m.pair_id for m in league.memberships if m.pair_id})
        if league.is_doubles
        else len(league.memberships)
    )
    inviter = db.query(models.User).filter(models.User.id == link.created_by).first()
    return schemas.LeagueInviteLinkInfoOut(
        league_id=league.id,
        league_name=league.name,
        sport_id=league.sport_id,
        sport_name=league.sport.name if league.sport else "",
        is_doubles=bool(league.is_doubles),
        joined=joined,
        capacity=league.capacity,
        level_min=league.level_min if league.level_min is not None else models.RATING_MIN,
        level_max=league.level_max if league.level_max is not None else models.RATING_MAX,
        inviter_name=inviter.name if inviter else "",
        is_member=any(m.user_id == current_user.id for m in league.memberships),
        is_full=league.capacity is not None and joined >= league.capacity,
        revoked=link.revoked_at is not None,
    )


@router.post("/invite-links/{token}/redeem", response_model=schemas.LeagueOut)
def redeem_league_invite_link(
    token: str,
    payload: schemas.JoinLeagueRequest = schemas.JoinLeagueRequest(),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    link = _load_invite_link(db, token)
    if link.revoked_at is not None:
        raise HTTPException(status_code=403, detail="קישור ההזמנה כבר לא בתוקף")
    # Holding the token is the invitation; everything else — capacity, the
    # level range, needing a pair — is still checked where it always was.
    return _join_league_core(db, link.league, current_user, payload.pair_id, invited=True)
