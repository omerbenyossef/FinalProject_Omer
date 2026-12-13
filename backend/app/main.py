import os
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Enum, inspect, text

from . import models
from .database import Base, engine, SessionLocal
from .routers import (
    activity,
    auth,
    cities,
    chat,
    home,
    friendly,
    open_games,
    leagues,
    matches,
    notifications,
    open_matches,
    ops,
    pairs,
    players,
    push,
    ratings,
    schedule,
    sports,
    venues,
    safety,
)

Base.metadata.create_all(bind=engine)


def add_missing_columns() -> None:
    """create_all only creates brand-new tables; existing tables never get
    columns added to models after their first deploy. Patch the gap in for
    each already-existing table so schema changes don't need a migration
    tool."""
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        existing_columns = {col["name"] for col in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_columns:
                continue
            col_type = column.type.compile(engine.dialect)
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {col_type}'))


add_missing_columns()


def backfill_league_is_open() -> None:
    """League.is_open used to be inferred from join_code IS NULL, but that
    field gets overwritten the moment anyone fetches an invite code for an
    open league (round 110's "share this code with friends" reuse of the
    existing endpoint) — silently hiding the league from open-leagues browse
    forever after. Give is_open its own persisted value, seeded once from
    the join_code state at the moment this column first appears."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE leagues SET is_open = (join_code IS NULL) WHERE is_open IS NULL"))


backfill_league_is_open()


def add_missing_enum_values() -> None:
    """Postgres enum columns don't pick up new Python enum.Enum members on
    their own (SQLite has no such constraint, so this only matters in
    production) — ALTER TYPE ... ADD VALUE for anything the model defines
    that the DB type doesn't have yet."""
    if engine.dialect.name != "postgresql":
        return
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if not isinstance(column.type, Enum):
                continue
            enum_name = column.type.name
            python_values = (
                [e.value for e in column.type.enum_class] if column.type.enum_class else column.type.enums
            )
            with engine.begin() as conn:
                existing = (
                    conn.execute(
                        text(
                            "SELECT enumlabel FROM pg_enum "
                            "JOIN pg_type ON pg_enum.enumtypid = pg_type.oid "
                            "WHERE pg_type.typname = :name"
                        ),
                        {"name": enum_name},
                    )
                    .scalars()
                    .all()
                )
                for value in python_values:
                    if value not in existing:
                        conn.execute(text(f'ALTER TYPE "{enum_name}" ADD VALUE IF NOT EXISTS \'{value}\''))


add_missing_enum_values()


def relax_matches_league_id() -> None:
    """matches.league_id was NOT NULL until friendly matches (which have no
    league) shipped; add_missing_columns() only adds new columns, it can't
    loosen an existing one, so drop the constraint by hand on Postgres. SQLite
    (local dev) recreates the whole table from the model on a fresh file, so
    nothing to do there."""
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE matches ALTER COLUMN league_id DROP NOT NULL"))


relax_matches_league_id()

DEFAULT_SPORTS = ["טניס", "פאדל", "כדורגל", "כדורסל", "כדורעף", "שחמט"]


def seed_sports() -> None:
    db = SessionLocal()
    try:
        existing = {s.name for s in db.query(models.Sport).all()}
        for name in DEFAULT_SPORTS:
            if name not in existing:
                db.add(models.Sport(name=name))
        db.commit()
    finally:
        db.close()


seed_sports()


# 213a — the fixed list of places. Free text made "תל אביב", "ת״א" and
# "Tel Aviv" three different areas, so a filter on any of them found a third
# of the games. Both names live on one row; the client shows whichever the
# reader is reading in. The list is the places people actually play in, and
# grows by adding a line here rather than by somebody typing.
DEFAULT_CITIES = [
    ("Tel Aviv", "תל אביב"),
    ("Ramat Gan", "רמת גן"),
    ("Givatayim", "גבעתיים"),
    ("Herzliya", "הרצליה"),
    ("Ra'anana", "רעננה"),
    ("Kfar Saba", "כפר סבא"),
    ("Hod Hasharon", "הוד השרון"),
    ("Petah Tikva", "פתח תקווה"),
    ("Rishon LeZion", "ראשון לציון"),
    ("Holon", "חולון"),
    ("Bat Yam", "בת ים"),
    ("Rehovot", "רחובות"),
    ("Ness Ziona", "נס ציונה"),
    ("Modi'in", "מודיעין"),
    ("Jerusalem", "ירושלים"),
    ("Haifa", "חיפה"),
    ("Netanya", "נתניה"),
    ("Hadera", "חדרה"),
    ("Ashdod", "אשדוד"),
    ("Ashkelon", "אשקלון"),
    ("Be'er Sheva", "באר שבע"),
    ("Eilat", "אילת"),
    ("Tiberias", "טבריה"),
    ("Nahariya", "נהריה"),
    ("Kiryat Ono", "קריית אונו"),
    ("Ramat Hasharon", "רמת השרון"),
    ("Yehud", "יהוד"),
    ("Rosh Ha'ayin", "ראש העין"),
    ("Lod", "לוד"),
    ("Ramla", "רמלה"),
]


def seed_cities() -> None:
    db = SessionLocal()
    try:
        existing = {c.name_he for c in db.query(models.City).all()}
        for name_en, name_he in DEFAULT_CITIES:
            if name_he not in existing:
                db.add(models.City(name_en=name_en, name_he=name_he))
        db.commit()
    finally:
        db.close()


seed_cities()


def backfill_user_cities() -> None:
    """`area` used to be whatever a player typed, and other players read it.
    It is a city off the list now; the ones that already named a city are
    matched to it and normalised. Anything that matched nothing is left
    alone — it is the player's own text, and the next time they open the
    area row they pick a city and it is replaced."""
    db = SessionLocal()
    try:
        people = (
            db.query(models.User)
            .filter(models.User.city_id.is_(None), models.User.area.isnot(None))
            .all()
        )
        if not people:
            return
        by_name = {}
        for city in db.query(models.City).all():
            by_name[city.name_he.strip()] = city
            by_name[city.name_en.strip().lower()] = city
        changed = 0
        for person in people:
            text = (person.area or "").strip()
            city = by_name.get(text) or by_name.get(text.lower())
            if city:
                person.city_id = city.id
                person.area = city.name_he
                changed += 1
        if changed:
            db.commit()
    finally:
        db.close()


backfill_user_cities()


def backfill_photo_keys() -> None:
    """Photos uploaded before the key existed are reachable at an address
    that is just the player's id. One key each, once, and the old address
    stops working."""
    import secrets as _secrets

    db = SessionLocal()
    try:
        people = (
            db.query(models.User)
            .filter(models.User.photo.isnot(None), models.User.photo_key.is_(None))
            .all()
        )
        if not people:
            return
        for person in people:
            person.photo_key = _secrets.token_urlsafe(16)
        db.commit()
    finally:
        db.close()


backfill_photo_keys()


def clear_public_league_codes() -> None:
    """A public league is joined from the open list, not with a code, but
    get_invite_code used to mint one for any league whose "invite a friend"
    button was tapped — and the join check then demanded it. The check is
    fixed; this clears the codes it left behind so the data says the same
    thing as the rule."""
    db = SessionLocal()
    try:
        stale = (
            db.query(models.League)
            .filter(models.League.is_open.is_(True), models.League.join_code.isnot(None))
            .all()
        )
        for league in stale:
            league.join_code = None
        if stale:
            db.commit()
    finally:
        db.close()


clear_public_league_codes()


def backfill_intro_seen() -> None:
    """Anyone already playing has plainly finished the intro, whatever this
    browser remembers. The flag used to live only in localStorage, so players
    who switched device, installed the PWA or simply left the app alone for a
    week were shown "three ways to play" again on top of a running season.
    Marking them here means they don't have to sit through it once more just
    to set the flag the new way."""
    db = SessionLocal()
    try:
        active_ids = {
            r[0] for r in db.query(models.LeagueMembership.user_id).distinct().all()
        }
        for column in (models.Match.player1_id, models.Match.player2_id):
            active_ids.update(r[0] for r in db.query(column).distinct().all() if r[0])
        if not active_ids:
            return
        stale = (
            db.query(models.User)
            .filter(models.User.id.in_(active_ids), models.User.intro_seen_at.is_(None))
            .all()
        )
        for user in stale:
            user.intro_seen_at = datetime.utcnow()
        if stale:
            db.commit()
    finally:
        db.close()


backfill_intro_seen()


def backfill_league_levels() -> None:
    """add_missing_columns() only adds the column; it can't set a default for
    rows that already existed, so leagues created before level ranges shipped
    would otherwise sit at NULL. Give them the full, unrestricted range."""
    db = SessionLocal()
    try:
        db.query(models.League).filter(models.League.level_min.is_(None)).update(
            {models.League.level_min: models.RATING_MIN}, synchronize_session=False
        )
        db.query(models.League).filter(models.League.level_max.is_(None)).update(
            {models.League.level_max: models.RATING_MAX}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


backfill_league_levels()


def backfill_match_kind() -> None:
    """Same gap as backfill_league_levels(): add_missing_columns() can't set
    a default for rows that already existed, so matches created before a
    non-optional column shipped have it as NULL — which fails
    MatchOut/NextMatchEntry validation on read since none of these fields are
    Optional. Backfill each to the value every pre-existing match always
    implicitly had (it was a league match, always required confirmation, and
    had no schedule-coordination step to confirm)."""
    db = SessionLocal()
    try:
        db.query(models.Match).filter(models.Match.kind.is_(None)).update(
            {models.Match.kind: models.MatchKind.league}, synchronize_session=False
        )
        db.query(models.Match).filter(models.Match.requires_confirmation.is_(None)).update(
            {models.Match.requires_confirmation: True}, synchronize_session=False
        )
        db.query(models.Match).filter(models.Match.schedule_confirmed.is_(None)).update(
            {models.Match.schedule_confirmed: False}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


backfill_match_kind()


def backfill_player_rating_competitive() -> None:
    """Same gap as backfill_league_levels(): add_missing_columns() can't set
    a default for rows that already existed, so ratings created before the
    competitive-route questionnaire path shipped would otherwise sit at NULL.
    They all came from the standard 5-question path, so False is correct."""
    db = SessionLocal()
    try:
        db.query(models.PlayerRating).filter(models.PlayerRating.competitive.is_(None)).update(
            {models.PlayerRating.competitive: False}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


backfill_player_rating_competitive()


def backfill_notification_preferences() -> None:
    """settings114b.md added notification-preference columns to User; existing
    rows predate them and would otherwise sit at NULL forever (add_missing_columns
    can't apply a default retroactively)."""
    db = SessionLocal()
    try:
        db.query(models.User).filter(models.User.notify_time_proposals.is_(None)).update(
            {models.User.notify_time_proposals: True}, synchronize_session=False
        )
        db.query(models.User).filter(models.User.notify_round_opens.is_(None)).update(
            {models.User.notify_round_opens: True}, synchronize_session=False
        )
        db.query(models.User).filter(models.User.quiet_hours_from.is_(None)).update(
            {models.User.quiet_hours_from: "22:00"}, synchronize_session=False
        )
        db.query(models.User).filter(models.User.quiet_hours_to.is_(None)).update(
            {models.User.quiet_hours_to: "08:00"}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


backfill_notification_preferences()


def backfill_rating_samples() -> None:
    """homeformandratingchart125a.md — rating_samples is a brand-new table, so
    create_all() makes it but leaves it empty; existing ratings have no history
    to reconstruct, so each gets one opening sample (current level, at the
    point it was finalized if known) as the chart's starting point."""
    db = SessionLocal()
    try:
        has_sample = {
            (s.user_id, s.sport_id)
            for s in db.query(models.RatingSample.user_id, models.RatingSample.sport_id).all()
        }
        for rating in db.query(models.PlayerRating).all():
            if (rating.user_id, rating.sport_id) in has_sample:
                continue
            db.add(
                models.RatingSample(
                    user_id=rating.user_id,
                    sport_id=rating.sport_id,
                    match_id=None,
                    level_before=rating.level,
                    level_after=rating.level,
                    created_at=rating.finalized_at or datetime.utcnow(),
                )
            )
        db.commit()
    finally:
        db.close()


backfill_rating_samples()


def normalize_emails() -> None:
    """Addresses used to be stored however they were typed, which let the same
    person hold two accounts and let a capital letter impersonate the admin.
    They are lowered on the way in now; these are the rows that predate that.
    A pair that would collide is left alone — merging two accounts is not
    something a boot-time sweep should decide."""
    db = SessionLocal()
    try:
        users = db.query(models.User).all()
        taken = {u.email.strip().lower() for u in users}
        for user in users:
            lowered = user.email.strip().lower()
            if lowered == user.email:
                continue
            sharing = [u.id for u in users if u.email.strip().lower() == lowered]
            if len(sharing) > 1:
                # The ids, not the address: the log says enough to go and look
                # without becoming a list of who uses the app.
                print(f"[startup] accounts {sharing} share an address; left as they are")
                continue
            user.email = lowered
        db.commit()
    finally:
        db.close()


normalize_emails()

app = FastAPI(title="Amateur Sports League API")

# A browser will send a request from any page to any origin; what it will not
# do is let that page READ the answer unless the answer says it may. "*" said
# every page may, which is only harmless for as long as every endpoint is
# either public or guarded by a header the attacking page cannot set. That is
# a promise about the whole API, kept by hand, forever — cheaper to name the
# two origins that are actually ours.
DEFAULT_ORIGINS = [
    "https://rallyou.com",
    "https://www.rallyou.com",
    # Still ours, and still served: the move to the real domain does not break
    # a link somebody already has.
    "https://final-project-omer-chi.vercel.app",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    # Vercel gives every deploy its own preview URL; they are all ours.
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(sports.router)
app.include_router(leagues.router)
app.include_router(matches.router)
app.include_router(players.router)
app.include_router(push.router)
app.include_router(ratings.router)
app.include_router(pairs.router)
app.include_router(friendly.router)
app.include_router(open_games.router)
app.include_router(home.router)
app.include_router(open_matches.router)
app.include_router(schedule.router)
app.include_router(ops.router)
app.include_router(chat.router)
app.include_router(venues.router)
app.include_router(notifications.router)
app.include_router(activity.router)
app.include_router(cities.router)
app.include_router(safety.router)


@app.get("/health")
def health():
    return {"status": "ok"}
