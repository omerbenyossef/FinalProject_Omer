import base64
import secrets
import binascii
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..auth import get_current_user
from ..safety import blocked_ids, is_blocked, i_blocked
from ..database import get_db
from ..match_sides import my_side_is_first
from .activity import _near_level
from .matches import _auto_confirm_overdue
from .leagues import get_standings
from ..rating_utils import match_winner_id, round_to_half

router = APIRouter(prefix="/players", tags=["players"])

RANKINGS_MIN_MATCHES_FOR_RECORD = 5
RANKINGS_PAGE_LIMIT = 50


def _ntrp_ranked_entries(db, sport_id):
    """Every rated player in a sport, sorted by NTRP desc (tie-break win% then
    id), with wins/losses/matches_played/rank computed. Shared by /rankings'
    default sort and the player-profile endpoint's global-rank stat."""
    ratings = (
        db.query(models.PlayerRating)
        .options(joinedload(models.PlayerRating.user))
        .filter(models.PlayerRating.sport_id == sport_id)
        .all()
    )
    rating_by_user = {r.user_id: r for r in ratings}
    user_ids = list(rating_by_user.keys())

    matches = (
        db.query(models.Match)
        .outerjoin(models.League)
        .filter(
            models.Match.status == models.MatchStatus.completed,
            or_(models.League.sport_id == sport_id, models.Match.sport_id == sport_id),
            or_(models.Match.player1_id.in_(user_ids), models.Match.player2_id.in_(user_ids)),
        )
        .all()
        if user_ids
        else []
    )

    record = {uid: {"wins": 0, "losses": 0} for uid in user_ids}
    for m in matches:
        winner_id = match_winner_id(m)
        if winner_id is None:
            continue
        loser_id = m.player2_id if winner_id == m.player1_id else m.player1_id
        if winner_id in record:
            record[winner_id]["wins"] += 1
        if loser_id in record:
            record[loser_id]["losses"] += 1

    entries = []
    for uid in user_ids:
        rating = rating_by_user[uid]
        wins = record[uid]["wins"]
        losses = record[uid]["losses"]
        played = wins + losses
        entries.append(
            {
                "id": uid,
                "display_name": rating.user.name,
                "photo_url": rating.user.photo_url,
                "ntrp": round_to_half(rating.level),
                "wins": wins,
                "losses": losses,
                "matches_played": played,
                "win_pct": round(wins / played * 100) if played else 0,
            }
        )
    entries.sort(key=lambda e: (-e["ntrp"], -e["win_pct"], e["id"]))
    for i, e in enumerate(entries):
        e["rank"] = i + 1
    return entries, rating_by_user, record


@router.get("/rankings", response_model=schemas.RankingsOut)
def rankings(
    sport_id: int,
    sort: str = "ntrp",
    cursor: Optional[str] = None,
    limit: int = RANKINGS_PAGE_LIMIT,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if sort not in ("ntrp", "record"):
        raise HTTPException(status_code=400, detail="Invalid sort")
    _auto_confirm_overdue(db)

    entries, rating_by_user, record = _ntrp_ranked_entries(db, sport_id)

    if sort == "record":
        entries = [e for e in entries if e["matches_played"] >= RANKINGS_MIN_MATCHES_FOR_RECORD]
        entries.sort(key=lambda e: (-e["win_pct"], -e["matches_played"], e["id"]))
        for i, e in enumerate(entries):
            e["rank"] = i + 1

    total = len(entries)
    try:
        offset = max(0, int(cursor)) if cursor else 0
    except ValueError:
        offset = 0
    page = entries[offset : offset + limit]
    next_cursor = str(offset + limit) if offset + limit < total else None

    me_entry = next((e for e in entries if e["id"] == current_user.id), None)
    if me_entry:
        me_out = schemas.RankingsMeOut(
            rank=me_entry["rank"],
            display_name=me_entry["display_name"],
            ntrp=me_entry["ntrp"],
            wins=me_entry["wins"],
            losses=me_entry["losses"],
            win_pct=me_entry["win_pct"],
            matches_played=me_entry["matches_played"],
        )
    else:
        my_rating = rating_by_user.get(current_user.id)
        my_record = record.get(current_user.id, {"wins": 0, "losses": 0})
        played = my_record["wins"] + my_record["losses"]
        me_out = schemas.RankingsMeOut(
            rank=None,
            display_name=current_user.name,
            ntrp=round_to_half(my_rating.level) if my_rating else None,
            wins=my_record["wins"],
            losses=my_record["losses"],
            win_pct=round(my_record["wins"] / played * 100) if played else 0,
            matches_played=played,
        )

    return schemas.RankingsOut(
        total=total,
        me=me_out,
        players=[schemas.RankingsPlayerOut(**e) for e in page],
        next_cursor=next_cursor,
        min_matches=RANKINGS_MIN_MATCHES_FOR_RECORD,
    )


@router.get("/near-me", response_model=schemas.PlayersNearMeOut)
def players_near_me(
    sport_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """How many players at this player's level are in their area, and three
    of their faces.

    Declared above the /{player_id} routes on purpose: FastAPI matches in
    order, and "near-me" would otherwise be read as a player id.

    The same reach the feed uses, so the two cannot disagree about who counts
    as nearby — one of them saying "4 players at your level" while the other
    shows nobody would make both look broken."""
    near = _near_level(db, current_user, sport_id)
    near.discard(current_user.id)
    near -= blocked_ids(db, current_user.id)
    if not near:
        return schemas.PlayersNearMeOut(
            count=0, area=current_user.area, area_en=current_user.area_en, people=[]
        )
    people = (
        db.query(models.User)
        .filter(models.User.id.in_(near))
        .order_by(models.User.photo.is_(None), models.User.id.desc())
        .limit(3)
        .all()
    )
    return schemas.PlayersNearMeOut(
        count=len(near),
        area=current_user.area,
        area_en=current_user.area_en,
        people=[
            schemas.PairPlayerOut(
                id=u.id, name=u.name, photo_url=u.photo_url, area=u.area, area_en=u.area_en
            )
            for u in people
        ],
    )


@router.get("/{opponent_id}/head-to-head", response_model=schemas.HeadToHeadOut)
def head_to_head(
    opponent_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _auto_confirm_overdue(db)
    opponent = db.query(models.User).filter(models.User.id == opponent_id).first()
    if not opponent:
        raise HTTPException(status_code=404, detail="Player not found")

    matches = (
        db.query(models.Match)
        .options(joinedload(models.Match.league))
        .filter(
            models.Match.status == models.MatchStatus.completed,
            or_(
                and_(
                    models.Match.player1_id == current_user.id,
                    models.Match.player2_id == opponent_id,
                ),
                and_(
                    models.Match.player1_id == opponent_id,
                    models.Match.player2_id == current_user.id,
                ),
            ),
        )
        .order_by(models.Match.played_at.desc())
        .all()
    )

    wins = 0
    losses = 0
    match_list = []
    for m in matches:
        i_am_player1 = my_side_is_first(db, m, current_user.id)
        my_score = m.player1_score if i_am_player1 else m.player2_score
        opponent_score = m.player2_score if i_am_player1 else m.player1_score

        sets = m.sets
        if sets and not i_am_player1:
            sets = [
                {"player1_games": s["player2_games"], "player2_games": s["player1_games"]}
                for s in sets
            ]

        winner_id = match_winner_id(m)
        if winner_id == current_user.id:
            wins += 1
        elif winner_id is not None:
            losses += 1

        match_list.append(
            schemas.HeadToHeadMatch(
                id=m.id,
                kind=m.kind,
                league_id=m.league_id,
                league_name=m.league.name if m.league_id else None,
                round_number=m.round_number,
                my_score=my_score,
                opponent_score=opponent_score,
                sets=sets,
                played_at=m.played_at,
            )
        )

    return schemas.HeadToHeadOut(opponent=opponent, wins=wins, losses=losses, matches=match_list)


@router.get("/{player_id}/photo")
def player_photo(player_id: int, k: str | None = None, db: Session = Depends(get_db)):
    """The photo on its own, so a player's name and their picture don't have
    to travel together. The address can be cached for as long as the browser
    likes, because a new photo gets a new key.

    `k` is what stands in for a credential here: a browser's <img> cannot
    send an Authorization header, so the address is the secret. Without it
    the id was the whole address — and ids run 1, 2, 3, so anybody with no
    account could walk them and collect every face. A photo with no key yet
    (uploaded before this existed, and not yet backfilled) is still served
    unguarded rather than vanishing from every screen at once."""
    user = db.query(models.User).filter(models.User.id == player_id).first()
    if not user or not user.photo:
        raise HTTPException(status_code=404, detail="אין תמונה לשחקן הזה")
    if user.photo_key and not secrets.compare_digest(k or "", user.photo_key):
        raise HTTPException(status_code=404, detail="אין תמונה לשחקן הזה")
    prefix, _, payload = user.photo.partition(",")
    media_type = prefix[len("data:") : -len(";base64")] or "image/jpeg"
    try:
        raw = base64.b64decode(payload)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=404, detail="אין תמונה לשחקן הזה")
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def _row_is(row, user_id: int) -> bool:
    """Whether a standings row belongs to this player.

    Tolerant of both shapes on purpose: get_standings builds a singles table
    out of plain dicts and a doubles one out of StandingRow objects, and only
    FastAPI's response model makes them look alike over HTTP. Called directly,
    as here, it hands back whichever it built — so this read dictionaries and
    answered 500 for a shared doubles league, and reading attributes instead
    would only move the 500 to the singles ones.

    A doubles row has no single `user` at all: it is a pair, and the player is
    one of the two inside it.
    """
    get = (lambda key: row.get(key)) if isinstance(row, dict) else (lambda key: getattr(row, key, None))
    user = get("user")
    if user is not None:
        return (user["id"] if isinstance(user, dict) else user.id) == user_id
    side = get("side")
    if not side:
        return False
    players = side["players"] if isinstance(side, dict) else side.players
    return any((p["id"] if isinstance(p, dict) else p.id) == user_id for p in players or [])


@router.get("/{player_id}", response_model=schemas.PlayerProfileOut)
def get_player_profile(
    player_id: int,
    sport_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    player = db.query(models.User).filter(models.User.id == player_id).first()
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    # A block is not a 404 — the page exists, it just has nothing on it. A
    # missing page would be the app saying the account is gone, which is both
    # untrue and a different thing from "we two don't meet".
    if is_blocked(db, current_user.id, player_id):
        return schemas.PlayerProfileOut(
            id=player.id,
            name=player.name,
            joined_at=player.created_at,
            league_count=0,
            total_players=0,
            wins=0,
            losses=0,
            streak=0,
            unavailable=True,
            i_blocked=i_blocked(db, current_user.id, player_id),
        )
    _auto_confirm_overdue(db)

    entries, rating_by_user, record = _ntrp_ranked_entries(db, sport_id)
    total_players = len(entries)
    entry = next((e for e in entries if e["id"] == player_id), None)
    if entry:
        ntrp = entry["ntrp"]
        wins = entry["wins"]
        losses = entry["losses"]
        matches_played = entry["matches_played"]
        rank = entry["rank"] if matches_played >= RANKINGS_MIN_MATCHES_FOR_RECORD else None
    else:
        ntrp = None
        wins = 0
        losses = 0
        rank = None

    matches = (
        db.query(models.Match)
        .outerjoin(models.League)
        .filter(
            models.Match.status == models.MatchStatus.completed,
            or_(models.League.sport_id == sport_id, models.Match.sport_id == sport_id),
            or_(models.Match.player1_id == player_id, models.Match.player2_id == player_id),
        )
        .order_by(models.Match.played_at.desc())
        .all()
    )
    streak = 0
    streak_won = None
    for m in matches:
        winner_id = match_winner_id(m)
        if winner_id is None:
            continue  # undecided match — doesn't break or extend the streak
        won = winner_id == player_id
        if streak_won is None:
            streak_won = won
        if won != streak_won:
            break
        streak += 1

    league_count = (
        db.query(models.LeagueMembership)
        .join(models.League)
        .filter(models.LeagueMembership.user_id == player_id, models.League.sport_id == sport_id)
        .count()
    )

    my_league_ids = {
        m.league_id
        for m in db.query(models.LeagueMembership).filter(models.LeagueMembership.user_id == current_user.id)
    }
    their_shared_memberships = (
        db.query(models.LeagueMembership)
        .filter(
            models.LeagueMembership.user_id == player_id,
            models.LeagueMembership.league_id.in_(my_league_ids),
        )
        .all()
        if my_league_ids
        else []
    )
    shared_leagues = []
    for membership in their_shared_memberships:
        league = db.query(models.League).filter(models.League.id == membership.league_id).first()
        if not league:
            continue
        rows = get_standings(membership.league_id, db)
        my_rank = next((i + 1 for i, r in enumerate(rows) if _row_is(r, current_user.id)), None)
        their_rank = next((i + 1 for i, r in enumerate(rows) if _row_is(r, player_id)), None)
        shared_leagues.append(
            schemas.SharedLeagueOut(
                id=league.id,
                name=league.name,
                my_rank=my_rank,
                opponent_rank=their_rank,
                member_count=len(rows),
            )
        )

    return schemas.PlayerProfileOut(
        id=player.id,
        name=player.name,
        photo_url=player.photo_url,
        joined_at=player.created_at,
        league_count=league_count,
        ntrp=ntrp,
        rank=rank,
        total_players=total_players,
        wins=wins,
        losses=losses,
        streak=streak,
        streak_won=streak_won,
        shared_leagues=shared_leagues,
    )
