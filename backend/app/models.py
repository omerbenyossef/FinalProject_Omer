import enum
import os
from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Enum,
    JSON,
    UniqueConstraint,
    Float,
    Boolean,
    func,
    Text,
)
from sqlalchemy.orm import object_session, relationship

from .database import Base


class MatchStatus(str, enum.Enum):
    pending = "pending"
    pending_confirmation = "pending_confirmation"
    completed = "completed"
    disputed = "disputed"


class MatchKind(str, enum.Enum):
    league = "league"
    friendly = "friendly"


class FriendlyInviteStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    declined = "declined"


RATING_MIN = 1.5
RATING_MAX = 7.0
PROVISIONAL_MATCHES = 3


class PairStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    declined = "declined"
    dissolved = "dissolved"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    age = Column(Integer, nullable=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    # Set when the account is linked to a Google sign-in. Kept alongside the
    # email rather than instead of it: an email address can change hands, this
    # cannot, so it is what identifies a returning Google user.
    google_sub = Column(String, unique=True, index=True, nullable=True)
    reset_token = Column(String, unique=True, index=True, nullable=True)
    reset_token_expires = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    # A player invented by the demo league, so it can be shown to a club
    # without an empty table. They are kept out of every place real players
    # discover each other; null means a real person. See routers/ops.py.
    is_demo = Column(Boolean, nullable=True)
    # Safety. A suspended account can sign in and read, but cannot invite,
    # join or report a score; a banned one cannot sign in at all. needs_review
    # is raised automatically once three different people have reported the
    # same player, and is what puts them at the top of the admin's list.
    suspended_until = Column(DateTime, nullable=True)
    banned_at = Column(DateTime, nullable=True)
    needs_review = Column(Boolean, nullable=True)
    # Where this player is, as a row on the cities list rather than whatever
    # they typed. `area` is kept as that city's Hebrew name so the places that
    # compare two players' areas, and the lines that print one, keep working
    # unchanged — the city is the fact, `area` is its label.
    city_id = Column(Integer, ForeignKey("cities.id"), nullable=True)
    area = Column(String, nullable=True)
    travel_radius_km = Column(Float, nullable=True)
    # "he" (the default) or "en" — set from the app when the reader switches.
    language = Column(String, nullable=True)
    # 213a — the city whose games this player is looking at, and the last few
    # they looked at before it. Kept on the account rather than in the
    # browser: the phone and the laptop are the same person looking for a
    # game in the same place.
    last_city_id = Column(Integer, ForeignKey("cities.id"), nullable=True)
    recent_city_ids = Column(JSON, nullable=True)
    # "Tell me when somebody opens a game" — the one thing an empty list can
    # offer. Null is off; the city narrows it, and null city means anywhere.
    notify_open_games = Column(Boolean, nullable=True)
    notify_open_games_city_id = Column(Integer, ForeignKey("cities.id"), nullable=True)
    notify_time_proposals = Column(Boolean, nullable=False, default=True)
    notify_round_opens = Column(Boolean, nullable=False, default=True)
    quiet_hours_from = Column(String, nullable=True, default="22:00")
    quiet_hours_to = Column(String, nullable=True, default="08:00")

    # A small square JPEG as a data URL. It lives in the row rather than on
    # disk because the production filesystem doesn't survive a deploy, and it
    # is served by its own endpoint so it never rides along in the JSON that
    # carries a player's name.
    photo = Column(Text, nullable=True)
    photo_updated_at = Column(DateTime, nullable=True)
    # The photo endpoint takes no credentials — a browser's <img> cannot send
    # one — so the address is the secret instead. Without this the id was the
    # whole address, and ids run 1, 2, 3: anybody with no account at all could
    # walk them and collect every face. A new key on every upload, which also
    # makes it the cache-buster.
    photo_key = Column(String, nullable=True, index=True)
    # When this player finished the intro screens. It used to live only in the
    # browser's localStorage, so the intro came back on a second device, after
    # installing the PWA, and whenever iOS evicted the key — players who had
    # been using the app for weeks kept being told how to start.
    intro_seen_at = Column(DateTime, nullable=True)

    city = relationship("City", foreign_keys=[city_id])

    @property
    def area_en(self) -> str | None:
        """The same place, in English. Screens that print another player's
        area need both names, the way an open game's city carries both."""
        return self.city.name_en if self.city else None

    memberships = relationship("LeagueMembership", back_populates="user")
    push_subscriptions = relationship("PushSubscription", back_populates="user")

    @property
    def photo_url(self) -> str | None:
        """Where to fetch this player's photo, or None if they have none. The
        stamp lets the endpoint answer with a far-future cache, since a new
        photo means a new URL."""
        if not self.photo:
            return None
        if not self.photo_key:
            # A photo from before the key existed, until the backfill or the
            # next upload gives it one.
            stamp = int(self.photo_updated_at.timestamp()) if self.photo_updated_at else 0
            return f"/players/{self.id}/photo?v={stamp}"
        return f"/players/{self.id}/photo?k={self.photo_key}"

    @property
    def intro_seen(self) -> bool:
        return self.intro_seen_at is not None

    @property
    def is_admin(self) -> bool:
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        if not admin_email or self.email.strip().lower() != admin_email:
            return False
        # Addresses are stored lowered and are unique now, so at most one
        # account can hold this one. A duplicate made before that rule existed
        # would still match the line above, though, and that duplicate is
        # someone who registered the admin's address with a capital letter in
        # order to be handed the admin screen. Between two claimants the one
        # that registered first is the real one.
        session = object_session(self)
        if session is None:
            return True
        first = (
            session.query(User.id)
            .filter(func.lower(User.email) == admin_email)
            .order_by(User.id)
            .first()
        )
        return first is None or first[0] == self.id


# Which sports are normally played in pairs. A league still records its own
# answer — padel singles and tennis doubles both exist — and this is only the
# default a new one starts from.
DOUBLES_BY_DEFAULT = {"פאדל"}


class Sport(Base):
    __tablename__ = "sports"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)

    @property
    def plays_in_pairs(self) -> bool:
        """On the model rather than in the router, so that SportOut answers the
        same thing wherever it is nested. It was False inside LeagueOut and
        True from /sports, because only the latter filled it in by hand."""
        return self.name in DOUBLES_BY_DEFAULT

    leagues = relationship("League", back_populates="sport")


class League(Base):
    __tablename__ = "leagues"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(String, nullable=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    schedule_started_at = Column(DateTime, nullable=True)
    # Dead: replaced by LeagueInviteLink. The column stays because dropping one
    # is not something add_missing_columns can do, and an old row's value is
    # harmless now that nothing reads it.
    join_code = Column(String, nullable=True)
    is_open = Column(Boolean, nullable=True)
    best_of = Column(Integer, nullable=True, default=3)
    round_length_days = Column(Integer, nullable=True, default=7)
    level_min = Column(Float, nullable=False, default=RATING_MIN)
    level_max = Column(Float, nullable=False, default=RATING_MAX)
    capacity = Column(Integer, nullable=True)
    starts_at = Column(DateTime, nullable=True)
    location_name = Column(String, nullable=True)
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    planned_rounds = Column(Integer, nullable=True)
    # Whether this league is played in pairs. Set from the sport when a league
    # is created rather than derived from it on every read: padel singles and
    # tennis doubles both exist, and a league should not change shape because
    # someone later decides what its sport usually means.
    is_doubles = Column(Boolean, nullable=True)

    sport = relationship("Sport", back_populates="leagues")
    # Who opened it, so a list of leagues can say so without a query each.
    creator = relationship("User", foreign_keys=[created_by])
    memberships = relationship("LeagueMembership", back_populates="league", order_by="LeagueMembership.id")
    matches = relationship("Match", back_populates="league")


class LeagueMembership(Base):
    __tablename__ = "league_memberships"
    __table_args__ = (UniqueConstraint("league_id", "user_id", name="uq_league_user"),)

    id = Column(Integer, primary_key=True, index=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    # In a doubles league both members of the pair get a membership row, each
    # naming the pair. The table still answers "is this person in this
    # league", which is what most of the app asks, while the standings read
    # the pair.
    pair_id = Column(Integer, ForeignKey("pairs.id"), nullable=True, index=True)
    joined_at = Column(DateTime, default=datetime.utcnow)

    league = relationship("League", back_populates="memberships")
    user = relationship("User", back_populates="memberships")


class PlayerRating(Base):
    __tablename__ = "player_ratings"
    __table_args__ = (UniqueConstraint("user_id", "sport_id", name="uq_rating_user_sport"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False)
    level = Column(Float, nullable=False)
    provisional = Column(Boolean, default=True, nullable=False)
    matches_played = Column(Integer, default=0, nullable=False)
    competitive = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    finalized_at = Column(DateTime, nullable=True)

    user = relationship("User")
    sport = relationship("Sport")


class Pair(Base):
    """Two players who play together. In padel this is the thing that
    actually plays: it joins leagues, it has a rating, it has a history, and
    one person can belong to several of them at once with different partners.

    The players are stored with the lower id first so that the same two people
    are always the same row whichever of them asked; `proposed_by` remembers
    which one that was. There is deliberately no unique constraint over
    (sport, a, b): a pair that has been dissolved may be formed again, which a
    plain constraint would forbid, so "you already have a pair with this
    player" is enforced in the router instead."""

    __tablename__ = "pairs"

    id = Column(Integer, primary_key=True, index=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False, index=True)
    player_a_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    player_b_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    proposed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum(PairStatus), default=PairStatus.pending, nullable=False)

    # The pair's own rating, which is not the average of its members': it
    # starts there and then moves on this pair's results alone. The gap
    # between the two is what the players would call chemistry.
    level = Column(Float, nullable=True)
    provisional = Column(Boolean, default=True, nullable=False)
    matches_played = Column(Integer, default=0, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow)
    accepted_at = Column(DateTime, nullable=True)
    dissolved_at = Column(DateTime, nullable=True)

    sport = relationship("Sport")
    player_a = relationship("User", foreign_keys=[player_a_id])
    player_b = relationship("User", foreign_keys=[player_b_id])

    def other_player_id(self, user_id: int) -> int:
        return self.player_b_id if user_id == self.player_a_id else self.player_a_id

    @property
    def member_ids(self) -> tuple[int, int]:
        return (self.player_a_id, self.player_b_id)


def short_name(user) -> str:
    """A player's surname where they have one, for a label with no room for
    two full names."""
    if not user:
        return ""
    name = (user.name or "").strip()
    parts = name.split()
    return parts[-1] if len(parts) > 1 else name


def side_label(players) -> str:
    """How a side is named on a card: one name in singles, "Cohen/Levi" in
    doubles — surnames where there are two, so it fits a row."""
    live = [u for u in players if u]
    if not live:
        return ""
    if len(live) == 1:
        return live[0].name or ""
    return "/".join(short_name(u) for u in live)


class Match(Base):
    __tablename__ = "matches"

    id = Column(Integer, primary_key=True, index=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=True)
    kind = Column(Enum(MatchKind), default=MatchKind.league, nullable=False)
    invite_status = Column(Enum(FriendlyInviteStatus), nullable=True)
    requires_confirmation = Column(Boolean, default=True, nullable=False)
    scheduled_at = Column(DateTime, nullable=True)
    scheduled_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    schedule_confirmed = Column(Boolean, default=False, nullable=False)
    schedule_proposed_at = Column(DateTime, nullable=True)
    court = Column(String, nullable=True)
    duration_minutes = Column(Integer, nullable=True)
    player1_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    player2_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    # Set on a doubles match, where the side is a pair rather than a person.
    # player1_id/player2_id still name one player from each side, so that
    # everything written for singles keeps working while the doubles screens
    # are built on top.
    pair1_id = Column(Integer, ForeignKey("pairs.id"), nullable=True, index=True)
    pair2_id = Column(Integer, ForeignKey("pairs.id"), nullable=True, index=True)
    player1_score = Column(Integer, nullable=True)
    player2_score = Column(Integer, nullable=True)
    sets = Column(JSON, nullable=True)
    round_number = Column(Integer, nullable=True)
    status = Column(Enum(MatchStatus), default=MatchStatus.pending, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    played_at = Column(DateTime, nullable=True)
    reported_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    confirmed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    auto_confirm_at = Column(DateTime, nullable=True)
    corrected_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    corrected_sets = Column(JSON, nullable=True)
    dispute_note = Column(String, nullable=True)
    disputed_at = Column(DateTime, nullable=True)
    last_reminded_at = Column(DateTime, nullable=True)
    # The nag for a result waiting on the other side's answer keeps its own
    # counter: auto_remind_count belongs to the "you haven't reported yet" nag,
    # and a match passes through both.
    confirm_remind_count = Column(Integer, nullable=True)
    confirm_reminded_at = Column(DateTime, nullable=True)
    auto_remind_count = Column(Integer, default=0, nullable=False)
    # Separate counters for nagging about an unanswered time proposal: that
    # phase happens before the match, the result reminders after it, and one
    # must not eat the other's budget. Nullable because add_missing_columns
    # can only add nullable columns to a table that already exists.
    proposal_remind_count = Column(Integer, nullable=True)
    proposal_reminded_at = Column(DateTime, nullable=True)
    # open-matches-156a: when the viewer last nudged the opponent by hand from
    # the open-matches screen. Separate from the automatic sweeps' counters so
    # one can't rate-limit the other.
    manual_reminded_at = Column(DateTime, nullable=True)
    # A score somebody has reported as faked. The match keeps its result, but
    # it is held out of the table until an admin decides.
    under_review = Column(Boolean, nullable=True)
    void_reason = Column(String, nullable=True)

    @property
    def is_doubles(self) -> bool:
        return bool(self.pair1_id and self.pair2_id)

    @property
    def side1(self) -> list["User"]:
        """Side one's players: one in singles, two in doubles. Side one is
        always the player1 side, so this order matches how sets and scores are
        stored — see match_sides.sides, which answers the same question when a
        database session is at hand."""
        if self.pair1 and self.pair2:
            return [p for p in (self.pair1.player_a, self.pair1.player_b) if p]
        return [self.player1] if self.player1 else []

    @property
    def side2(self) -> list["User"]:
        if self.pair1 and self.pair2:
            return [p for p in (self.pair2.player_a, self.pair2.player_b) if p]
        return [self.player2] if self.player2 else []

    @property
    def side1_label(self) -> str:
        return side_label(self.side1)

    @property
    def side2_label(self) -> str:
        return side_label(self.side2)

    league = relationship("League", back_populates="matches")
    sport = relationship("Sport")
    venue = relationship("Venue")
    player1 = relationship("User", foreign_keys=[player1_id])
    player2 = relationship("User", foreign_keys=[player2_id])
    # Read-only on purpose: a match is given its pairs when it is created and
    # never reassigned. They exist so that serialising a match can walk to all
    # four players without the schema needing a database session.
    pair1 = relationship("Pair", foreign_keys=[pair1_id])
    pair2 = relationship("Pair", foreign_keys=[pair2_id])
    # Which venue, when it is one the app knows. `court` stays alongside it
    # for anywhere that isn't on the list.
    # (Databases created before this also carry booked_by/court_cost/
    # cost_claimed_at/cost_settled_at, from a court-cost feature that was
    # taken back out. They are nullable and nothing reads them.)
    venue_id = Column(Integer, ForeignKey("venues.id"), nullable=True)

    @property
    def venue_name(self) -> str | None:
        """The place, for the lists that only need its name."""
        return self.venue.name if self.venue is not None else None

    time_options = relationship(
        "MatchTimeOption",
        back_populates="match",
        cascade="all, delete-orphan",
        order_by="MatchTimeOption.start_at",
    )
    # Cascades so db.delete(match) takes the conversation with it. The two
    # places that delete matches in bulk clear these themselves — a bulk
    # delete() goes round the ORM and would leave them orphaned, which
    # Postgres refuses.
    messages = relationship(
        "MatchMessage",
        back_populates="match",
        cascade="all, delete-orphan",
        order_by="MatchMessage.id",
    )
    chat_reads = relationship("MatchChatRead", cascade="all, delete-orphan")

    @property
    def time_options_count(self) -> int:
        """Read straight off MatchOut, so every screen that offers a one-tap
        confirm can tell a single proposed time from a pick-one-of-several."""
        return len(self.time_options)


class MatchTimeOption(Base):
    """One slot inside a time proposal. A proposal can offer several, and the
    opponent picks one — that pick becomes the match's scheduled_at. A
    single-option proposal behaves exactly like the old one-time-only flow,
    and scheduled_at always holds the leading (earliest) option meanwhile, so
    everything that reads scheduled_at keeps working untouched."""

    __tablename__ = "match_time_options"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=False, index=True)
    start_at = Column(DateTime, nullable=False)
    duration_minutes = Column(Integer, nullable=True)
    proposed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    match = relationship("Match", back_populates="time_options")


class OpenGameStatus(str, enum.Enum):
    open = "open"
    cancelled = "cancelled"


class OpenGame(Base):
    """189b — a game somebody opened that anyone at the right level can join.

    Distinct from a friendly, which is offered to one named person, and from a
    league match, which the schedule creates. This one is a standing offer: a
    place, a time, a level range and a number of seats.

    Whether it is full is NOT stored. It is `seats_taken >= slots`, counted
    from the join rows — a stored flag and a participant list disagree the
    first time anybody cancels, and then the screen and the database tell two
    different stories. Derived, a cancellation reopens the game by arithmetic.
    """

    __tablename__ = "open_games"

    id = Column(Integer, primary_key=True, index=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # Set from the sport when the game is opened, like a league's: padel
    # singles and tennis doubles both exist, and a game should not change
    # shape because someone later decides what its sport usually means.
    is_doubles = Column(Boolean, nullable=True)
    venue_id = Column(Integer, ForeignKey("venues.id"), nullable=True)
    # Free text for a place the app does not know, alongside venue_id.
    court = Column(String, nullable=True)
    starts_at = Column(DateTime, nullable=False, index=True)
    duration_minutes = Column(Integer, nullable=True)
    level_min = Column(Float, nullable=False, default=RATING_MIN)
    level_max = Column(Float, nullable=False, default=RATING_MAX)
    # Counted in people, not courts: "4 players" and "2 courts" are the same
    # thing in padel and different in tennis.
    slots = Column(Integer, nullable=False, default=2)
    status = Column(Enum(OpenGameStatus), default=OpenGameStatus.open, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    cancelled_at = Column(DateTime, nullable=True)
    # The match this game turned into once its last seat was taken. A full game
    # IS a match: it has a chat, a score to report and a rating to move, and
    # all of that already exists for friendlies — so the game hands over to one
    # rather than growing its own copy of it.
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True, index=True)

    sport = relationship("Sport")
    venue = relationship("Venue")
    creator = relationship("User", foreign_keys=[created_by])
    match = relationship("Match", foreign_keys=[match_id])
    joins = relationship(
        "OpenGameJoin", back_populates="game", cascade="all, delete-orphan", order_by="OpenGameJoin.id"
    )

    @property
    def seats_taken(self) -> int:
        return len(self.joins)

    @property
    def seats_left(self) -> int:
        return max(0, (self.slots or 0) - self.seats_taken)

    @property
    def is_full(self) -> bool:
        return self.seats_left == 0

    @property
    def player_ids(self) -> set[int]:
        return {j.user_id for j in self.joins}

    @property
    def where(self) -> str:
        return (self.venue.name if self.venue else None) or self.court or ""


class OpenGameJoin(Base):
    """One person in an open game.

    In a doubles game both members of a pair get a row, each naming the pair —
    the same shape LeagueMembership uses, so "is this person in this game"
    stays answerable while the seats are still counted in people.
    """

    __tablename__ = "open_game_joins"
    __table_args__ = (UniqueConstraint("open_game_id", "user_id", name="uq_open_game_user"),)

    id = Column(Integer, primary_key=True, index=True)
    open_game_id = Column(Integer, ForeignKey("open_games.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    pair_id = Column(Integer, ForeignKey("pairs.id"), nullable=True, index=True)
    joined_at = Column(DateTime, default=datetime.utcnow)

    game = relationship("OpenGame", back_populates="joins")
    user = relationship("User", foreign_keys=[user_id])
    pair = relationship("Pair", foreign_keys=[pair_id])


class City(Base):
    """A place on a fixed list, so an area is one thing and not three.

    "Where" was free text and a user's `area` was whatever they typed, which
    meant "תל אביב", "ת״א" and "Tel Aviv" were three different cities and a
    filter on any of them found a third of the games. A row with both names
    on it is the same city however it is written or read."""

    __tablename__ = "cities"

    id = Column(Integer, primary_key=True, index=True)
    name_en = Column(String, nullable=False)
    name_he = Column(String, nullable=False)

    def label(self, language: str | None) -> str:
        return self.name_en if language == "en" else self.name_he


class Venue(Base):
    """A place people actually play, with the address that books it.

    "Where" used to be free text typed into each match, which meant the app
    could show it and nothing else. A venue is a row, so the booking button
    can open the right court instead of one hard-coded one — and so there is
    somewhere for a per-venue booking parameter to live later."""

    __tablename__ = "venues"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    area = Column(String, nullable=True)
    # Which game is played here. A padel complex has no business appearing to
    # someone arranging a tennis match — and the first link we had was exactly
    # that. Null means "any sport", for a venue that hosts several.
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=True)
    # Lazuz today, whatever books it tomorrow. Optional: a venue with no link
    # is still worth listing, it just doesn't offer the button.
    booking_url = Column(String, nullable=True)
    # A picture of the place, as a data URL. In the row and not on disk for the
    # same reason player photos are: the production filesystem doesn't survive
    # a deploy, so anything written to it is gone by the next one. Only the
    # admin can set it; players only ever see it.
    image = Column(Text, nullable=True)
    image_updated_at = Column(DateTime, nullable=True)
    # Which city this venue is in, from the fixed list. The game's city is
    # its venue's city: a game has no city of its own, because the court it
    # is played on cannot move.
    city_id = Column(Integer, ForeignKey("cities.id"), nullable=True, index=True)
    # hard | clay | grass. Only used to colour the drawn court a card falls
    # back to when the venue has no photograph — blue for hard, green for the
    # other two — so an unknown surface is no worse than a guess.
    surface = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def image_url(self) -> str | None:
        """Where to fetch this venue's picture, or None. The stamp means a new
        picture is a new URL, so the answer can be cached forever."""
        if not self.image:
            return None
        stamp = int(self.image_updated_at.timestamp()) if self.image_updated_at else 0
        return f"/venues/{self.id}/image?v={stamp}"

    sport = relationship("Sport")
    city = relationship("City")


class MatchMessage(Base):
    """A line of the two players' conversation about one match. Every match
    that is meant to be played has one — a league match from the moment it is
    drawn, a friendly once the invitation is accepted — because the questions
    it exists to answer ("running late", "which court?") are the same either
    way."""

    __tablename__ = "match_messages"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    match = relationship("Match", back_populates="messages")
    sender = relationship("User")


class MatchChatRead(Base):
    """How far each player has read. One row per player per match, so the
    unread count is a comparison rather than a flag per message."""

    __tablename__ = "match_chat_reads"
    __table_args__ = (UniqueConstraint("match_id", "user_id", name="uq_chat_read_match_user"),)

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    last_read_at = Column(DateTime, default=datetime.utcnow)


class RatingSample(Base):
    """homeformandratingchart125a.md — one row per rating change (plus an
    opening row from the questionnaire, match_id=None) so the home screen's
    12-month chart has something to draw. PlayerRating itself only ever
    stores the current level."""

    __tablename__ = "rating_samples"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True)
    level_before = Column(Float, nullable=False)
    level_after = Column(Float, nullable=False)
    opponent_level = Column(Float, nullable=True)
    won = Column(Boolean, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("endpoint", name="uq_push_endpoint"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    endpoint = Column(String, nullable=False)
    p256dh = Column(String, nullable=False)
    auth = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="push_subscriptions")


class FriendlyInviteLink(Base):
    __tablename__ = "friendly_invite_links"

    id = Column(Integer, primary_key=True, index=True)
    inviter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    inviter = relationship("User")
    sport = relationship("Sport")


class LeagueInviteLink(Base):
    """The way into a private league.

    It replaces the six-character join code, which the invited player had to be
    told and then type. This is never shown and never typed: it lives inside a
    share link, /leagues/invite/<token>, and the league id is no longer part of
    what authorises anything — which matters, because league ids run in
    sequence and were never a secret.

    Reusable rather than one-time, because "join my league" is said to several
    people at once, and revocable by minting a new one: a league has at most
    one live token, and creating another retires the one before it.
    """

    __tablename__ = "league_invite_links"

    id = Column(Integer, primary_key=True, index=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    league = relationship("League")


# The five things a player can be reported for, and where a report ends up.
# Plain strings rather than Enum columns: these are read by the admin screen
# and written by one endpoint, and a new Postgres type buys nothing.
REPORT_REASONS = ("no_show", "abusive", "fake_score", "fake_profile", "other")
REPORT_STATUSES = ("open", "dismissed", "warned", "suspended", "banned")


class Report(Base):
    """One person telling us about another.

    The reported player is never told who reported them — nothing in the app
    reads reporter_id except the admin screen — and the row outlives its
    answer, because the question "has this happened before" is most of what
    the next report is judged against.
    """

    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    reporter_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reported_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reason = Column(String, nullable=False)
    details = Column(Text, nullable=True)
    # The match it is about, when it is about one. A faked score is the case
    # that needs it: the result itself is what has to be put right.
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True, index=True)
    status = Column(String, nullable=False, default="open", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    admin_note = Column(Text, nullable=True)

    reporter = relationship("User", foreign_keys=[reporter_id])
    reported = relationship("User", foreign_keys=[reported_id])
    match = relationship("Match")


class Block(Base):
    """One player has decided they do not want to meet another.

    It works in both directions whichever of them pressed the button: the
    point of a block is that the two stop crossing paths, not that one of them
    gets a one-way mirror. League matches that already exist are left alone —
    removing them would break the table for six other people.
    """

    __tablename__ = "blocks"
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id", name="uq_block_pair"),)

    id = Column(Integer, primary_key=True, index=True)
    blocker_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    blocked_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    blocker = relationship("User", foreign_keys=[blocker_id])
    blocked = relationship("User", foreign_keys=[blocked_id])


class LeagueInvite(Base):
    """An invitation to one named player, sent inside the app.

    The share link is for somebody who is not here yet; this is for somebody
    who is. It carries a name, so the person being asked sees who asked and
    which league, and it can be declined — a link can only be ignored.

    A row survives its answer: an accepted or declined invitation is how the
    inviter's screen knows not to offer the same person again, and how a
    second invitation to somebody who said no stays a deliberate act.
    """

    __tablename__ = "league_invites"

    id = Column(Integer, primary_key=True, index=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=False, index=True)
    # Who is being asked.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    invited_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    # pending | accepted | declined. A plain string rather than an Enum: a new
    # Postgres type is not something add_missing_columns can create.
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    responded_at = Column(DateTime, nullable=True)

    league = relationship("League")
    user = relationship("User", foreign_keys=[user_id])
    inviter = relationship("User", foreign_keys=[invited_by])


class PairInviteLink(Base):
    """A one-time link asking somebody to be your partner.

    The point of it is the person who is not here yet: the candidate list can
    only offer people who already have an account, and most of anybody's padel
    partners do not. They open this, sign in, and come out of it already
    paired — rather than signing up, finding nothing, and having to be found.
    """

    __tablename__ = "pair_invite_links"

    id = Column(Integer, primary_key=True, index=True)
    inviter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    pair_id = Column(Integer, ForeignKey("pairs.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    inviter = relationship("User")
    sport = relationship("Sport")


class Notification(Base):
    """notifications155a.md — the in-app notification log. Every push the app
    sends lands here too (including ones the quiet-hours rule mutes, which
    silences the phone, not the record), plus past-tense rows written when the
    viewer acts on something. The "needs you" half of the notifications screen
    is NOT stored: it is derived live from match state, so it can never go
    stale against the thing it points at."""

    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # Event kind, e.g. round_open / result_confirmed / member_joined / acted.
    # Only round_open is tappable on the screen.
    type = Column(String, nullable=False, default="update")
    actor_name = Column(String, nullable=True)
    # The same line in English. Written at event time, because the wording is
    # built from state that has moved on by the time anyone reads the row.
    body_en = Column(Text, nullable=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True)
    # A finished sentence, built on the server — the client never assembles
    # notification copy from parts.
    body = Column(String, nullable=False)
    url = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    read_at = Column(DateTime, nullable=True)

    user = relationship("User", foreign_keys=[user_id])


class ActivityType(str, enum.Enum):
    """What happened. The feed shows other people playing, which is the one
    thing a league app has that a calendar does not."""

    match_result = "match_result"
    level_up = "level_up"
    player_joined = "player_joined"
    open_game_created = "open_game_created"
    league_started = "league_started"


class ActivityEvent(Base):
    """One thing that happened, worth telling the people around it about.

    Written at the moment it happens rather than derived later: a result can
    be corrected, a level moves on its own, and a feed assembled by querying
    history would have to re-derive the past every time anybody opened the
    home screen.

    The payload holds whatever that kind of event needs to be readable —
    a score, a new level, a count — so a new kind of event costs a row here
    and nothing in the schema."""

    __tablename__ = "activity_events"

    id = Column(Integer, primary_key=True, index=True)
    type = Column(Enum(ActivityType), nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    target_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    league_id = Column(Integer, ForeignKey("leagues.id"), nullable=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True)
    open_game_id = Column(Integer, ForeignKey("open_games.id"), nullable=True)
    sport_id = Column(Integer, ForeignKey("sports.id"), nullable=True, index=True)
    # Where it happened, so a feed can be "around you" rather than "around
    # everybody". Copied from the actor at write time: people move, and an
    # event belongs to the place it happened in.
    area = Column(String, nullable=True)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    actor = relationship("User", foreign_keys=[actor_user_id])
    target = relationship("User", foreign_keys=[target_user_id])
    league = relationship("League")


class ActivityReaction(Base):
    """A clap. One per person per event — the table says so rather than the
    code remembering to."""

    __tablename__ = "activity_reactions"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_reaction_once"),)

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("activity_events.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
