from datetime import datetime, timezone
from typing import Annotated, Optional

from pydantic import BaseModel, EmailStr, Field, PlainSerializer, field_validator

from .models import MatchStatus, MatchKind, FriendlyInviteStatus, PairStatus, RATING_MIN, RATING_MAX


def _utc_iso(value: datetime) -> str:
    """Naive datetimes in this codebase are UTC (datetime.utcnow()). Serialize
    them with an explicit offset: `new Date("2026-09-14T18:00:00")` in the
    browser means 18:00 *local*, which silently shifted every time the app
    showed by the viewer's UTC offset."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_utc_iso, return_type=str, when_used="json")]


class MessageOut(BaseModel):
    message: str


class PhotoUploadRequest(BaseModel):
    # "data:image/jpeg;base64,..." — the client downscales before sending.
    data_url: str


class DeleteAccountRequest(BaseModel):
    """The account's own address, typed out. See delete_account."""

    confirmation: str


class UpdateProfileRequest(BaseModel):
    # settings114b.md: each identity row (Name/Area/Travel radius) saves on
    # its own as soon as it's edited, so the client only ever sends the one
    # field that changed — every field here is optional, and update_profile
    # applies only whatever was actually provided.
    name: Optional[str] = None
    age: Optional[int] = None
    # An area is a city off the list now, not free text: "תל אביב", "ת״א" and
    # "Tel Aviv" were three different places, and a player could type a street
    # address into a field other players read. 0 clears it.
    city_id: Optional[int] = None
    travel_radius_km: Optional[float] = None
    # "he" or "en" — which language this player reads the app in, so pushes
    # can be written in it.
    language: Optional[str] = None
    # Only ever set to true — finishing the intro is not something to undo.
    intro_seen: Optional[bool] = None


class UpdateNotificationPreferencesRequest(BaseModel):
    time_proposals: Optional[bool] = None
    round_opens: Optional[bool] = None
    quiet_from: Optional[str] = None
    quiet_to: Optional[str] = None


class SetScore(BaseModel):
    player1_games: int
    player2_games: int


# A generous sanity ceiling, not a real tennis rule (the app doesn't model
# per-set formats/tiebreaks) — just enough to reject obviously-garbage input
# like a 999-game set without rejecting any real match.
MAX_GAMES_PER_SET = 30


def _validate_submitted_sets(sets: list[SetScore]) -> list[SetScore]:
    """Shared by every *input* schema that accepts reported/corrected/disputed
    set scores. Deliberately not attached to SetScore itself — that class is
    also used to read back already-stored historical matches, and a validator
    there would 500 any old row that happened to predate this check instead
    of just rejecting new bad input."""
    for s in sets:
        if s.player1_games < 0 or s.player2_games < 0:
            raise ValueError("תוצאת סט לא יכולה להיות שלילית")
        if s.player1_games == s.player2_games:
            raise ValueError("סט חייב להסתיים עם מנצח, לא בתיקו")
        if s.player1_games > MAX_GAMES_PER_SET or s.player2_games > MAX_GAMES_PER_SET:
            raise ValueError("תוצאת הסט לא סבירה")
    return sets


class RecentMatchEntry(BaseModel):
    opponent_id: int
    opponent_name: str
    my_sets: list[SetScore]
    won: bool
    kind: MatchKind = MatchKind.league
    league_name: Optional[str] = None
    played_at: Optional[UtcDatetime] = None


class UserStats(BaseModel):
    leagues: int
    matches_played: int
    wins: int
    losses: int = 0
    recent_matches: list[RecentMatchEntry] = []


class UserOut(BaseModel):
    id: int
    name: str
    age: Optional[int] = None
    email: EmailStr
    is_admin: bool = False
    # my-profile-171a shows the month the player joined.
    created_at: Optional[UtcDatetime] = None
    # Path to the photo endpoint, or None — never the image itself.
    photo_url: Optional[str] = None
    language: Optional[str] = None
    city_id: Optional[int] = None
    area: Optional[str] = None
    area_en: Optional[str] = None
    travel_radius_km: Optional[float] = None
    notify_time_proposals: bool = True
    notify_round_opens: bool = True
    quiet_hours_from: Optional[str] = None
    quiet_hours_to: Optional[str] = None
    # Server-side, so the intro doesn't reappear on another device.
    intro_seen: bool = False

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    """Opening an account with an address and a password, rather than through
    Google. Both doors lead to the same account: whichever one a person used
    first, the other can be added later."""

    name: str = Field(min_length=1)
    email: EmailStr
    password: str = Field(min_length=8)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class SetPasswordRequest(BaseModel):
    """Giving an account a password it did not have, or replacing the one it
    has. The old password is not asked for: whoever is holding a valid token
    has already proved who they are, which is the same reasoning the account
    deletion endpoint uses."""

    password: str = Field(min_length=8)


class GoogleSignIn(BaseModel):
    """The JWT Google's button handed the browser. Verified server-side."""

    credential: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ForgotPasswordOut(MessageOut):
    # Only set on a machine with no mail configured — see forgot_password.
    reset_token: Optional[str] = None


class SportOut(BaseModel):
    id: int
    name: str
    # Whether this sport is normally played in pairs, which is what tells the
    # screens to ask for a partner before anything else. A single league can
    # still say otherwise; this is the sport's habit, not a league's rule.
    plays_in_pairs: bool = False

    class Config:
        from_attributes = True


class LeagueCreate(BaseModel):
    name: str
    description: Optional[str] = None
    sport_id: int
    is_open: bool = False
    best_of: Optional[int] = None
    round_length_days: Optional[int] = None
    level_min: Optional[float] = None
    level_max: Optional[float] = None
    capacity: Optional[int] = None
    starts_at: Optional[UtcDatetime] = None
    location_name: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    planned_rounds: Optional[int] = None
    # Left unset, this follows the sport: padel is played in pairs, everything
    # else one against one.
    is_doubles: Optional[bool] = None


class LeagueRulesUpdate(BaseModel):
    best_of: Optional[int] = None
    round_length_days: Optional[int] = None
    level_min: Optional[float] = None
    level_max: Optional[float] = None
    capacity: Optional[int] = None
    starts_at: Optional[UtcDatetime] = None
    clear_capacity: bool = False
    clear_starts_at: bool = False
    location_name: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    planned_rounds: Optional[int] = None
    clear_planned_rounds: bool = False


class MyNextMatchSummary(BaseModel):
    opponent_name: str
    round_number: Optional[int] = None


class LeagueOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    sport: SportOut
    member_count: int = 0
    created_by: int
    # 193a prints who opened the league on the card. The id alone could not say
    # it, and a second round trip per league to find out would be absurd.
    creator_name: str = ""
    created_at: Optional[UtcDatetime] = None
    schedule_started_at: Optional[UtcDatetime] = None
    is_open: bool = False
    best_of: Optional[int] = None
    round_length_days: Optional[int] = None
    level_min: Optional[float] = None
    level_max: Optional[float] = None
    capacity: Optional[int] = None
    starts_at: Optional[UtcDatetime] = None
    location_name: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    planned_rounds: Optional[int] = None
    # Whether this league is played in pairs. The screens need it to know
    # whether joining asks for a partner and whether the table prints one name
    # or two.
    #
    # The column is nullable, because add_missing_columns can only add a
    # nullable one — so every league that existed before pairs did reads NULL
    # here, and a plain `bool` rejects it. Validating before the field is
    # parsed is what keeps those leagues loading at all; without it
    # /leagues/ answers 500 for everybody, which the browser then reports as a
    # CORS error and sends you looking in the wrong place entirely.
    is_doubles: bool = False

    @field_validator("is_doubles", mode="before")
    @classmethod
    def _null_is_singles(cls, value):
        return False if value is None else value
    my_rank: Optional[int] = None
    my_members_total: Optional[int] = None
    my_wins: Optional[int] = None
    my_losses: Optional[int] = None
    my_win_rate: Optional[int] = None
    my_rank_trend: Optional[int] = None
    my_next_match: Optional[MyNextMatchSummary] = None

    class Config:
        from_attributes = True


class OpenLeagueOut(BaseModel):
    id: int
    name: str
    location_name: Optional[str] = None
    distance_km: Optional[float] = None
    rounds: Optional[int] = None
    round_length_days: int = 7
    level_min: float
    level_max: float
    joined: int
    capacity: Optional[int] = None
    starts_at: Optional[UtcDatetime] = None
    is_full: bool = False
    best_fit: bool = False
    # This player's own level is outside the league's range, so joining would
    # be refused. The row is still listed — seeing what exists is worth more
    # than a tidy list — and says so instead of finding out on the tap.
    out_of_level: bool = False
    # None when the viewer has no level for this sport at all, which is a
    # different thing from being outside the range.
    my_level: Optional[float] = None


class LeaguePreviewPlayerOut(BaseModel):
    """A member of the league as shown before joining — no email, no phone."""

    id: int
    display_name: str
    level: Optional[float] = None
    provisional: bool = True
    joined_at: Optional[UtcDatetime] = None


class LevelBucketOut(BaseModel):
    level: float
    count: int


class LeaguePreviewOut(BaseModel):
    id: int
    name: str
    sport_id: int
    sport_name: str
    location_name: Optional[str] = None
    distance_km: Optional[float] = None
    starts_at: Optional[UtcDatetime] = None
    rounds: Optional[int] = None
    weeks: Optional[int] = None
    round_length_days: int = 7
    best_of: int = 3
    joined: int
    capacity: Optional[int] = None
    level_min: float
    level_max: float
    players: list[LeaguePreviewPlayerOut] = []
    level_buckets: list[LevelBucketOut] = []
    is_member: bool = False
    # A public league is joined from the open list; a private one by its code.
    # The screen shows the code only for the second kind.
    is_open: bool = False
    # A pairs league counts and admits pairs, so the screen says "4 pairs"
    # rather than "8 players" and asks for a partner before it asks anything
    # else. The roster below stays a list of people: who is already in is the
    # question somebody has at this point, whichever way they are grouped.
    is_doubles: bool = False
    # Same two as OpenLeagueOut: why this player cannot join, said before they
    # press the button rather than after.
    out_of_level: bool = False
    my_level: Optional[float] = None
    # Whose level my_level is: in a doubles league the entrant is the pair,
    # so the screen names the pair rather than the person reading it.
    my_level_is_pair: bool = False


class MemberOut(BaseModel):
    id: int
    name: str
    # Read off the User model's own property, so every screen that draws a
    # player — standings, opponents, match rows — can show their face.
    photo_url: Optional[str] = None

    class Config:
        from_attributes = True


class PairPlayerOut(BaseModel):
    """A partner, or somebody who could be one. Deliberately not UserOut:
    that carries the person's email address, and nothing on these screens
    needs it."""

    id: int
    name: str
    photo_url: Optional[str] = None
    area: Optional[str] = None
    area_en: Optional[str] = None

    class Config:
        from_attributes = True


class JoinLeagueRequest(BaseModel):
    # Required by a doubles league and refused by a singles one: in padel it
    # is the pair that enters, not the person.
    pair_id: Optional[int] = None


class MatchCreate(BaseModel):
    opponent_id: int


class PushSubscriptionKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscriptionIn(BaseModel):
    endpoint: str
    keys: PushSubscriptionKeys


class PushUnsubscribeIn(BaseModel):
    endpoint: str


class MatchScoreUpdate(BaseModel):
    sets: list[SetScore]

    @field_validator("sets")
    @classmethod
    def _validate_sets(cls, sets: list[SetScore]) -> list[SetScore]:
        return _validate_submitted_sets(sets)


class MatchCorrection(BaseModel):
    sets: list[SetScore]
    note: Optional[str] = None

    @field_validator("sets")
    @classmethod
    def _validate_sets(cls, sets: list[SetScore]) -> list[SetScore]:
        return _validate_submitted_sets(sets)


class MatchTimeOptionOut(BaseModel):
    id: int
    start_at: UtcDatetime
    duration_minutes: Optional[int] = None

    class Config:
        from_attributes = True


class MatchScheduleProposal(BaseModel):
    # One proposal, one or more slots. `scheduled_at` is the single-slot form
    # (still what a one-time proposal sends); `scheduled_at_options` carries
    # the pick-one-of-several form. At least one of them has to be there.
    scheduled_at: Optional[UtcDatetime] = None
    scheduled_at_options: list[UtcDatetime] = []
    court: Optional[str] = None
    # A venue from the app's own list. `court` still carries a free-text
    # place for anywhere that isn't on it.
    venue_id: Optional[int] = None
    duration_minutes: Optional[int] = None
    override_conflict_warning: bool = False


class ScheduleConfirmRequest(BaseModel):
    override_conflict_warning: bool = False
    # Which of the proposed slots the opponent picked. Omitted means "the time
    # this screen showed me", i.e. the leading option.
    option_id: Optional[int] = None


class MatchOut(BaseModel):
    id: int
    league_id: Optional[int] = None
    kind: MatchKind = MatchKind.league
    invite_status: Optional[FriendlyInviteStatus] = None
    requires_confirmation: bool = True
    scheduled_at: Optional[UtcDatetime] = None
    scheduled_by: Optional[int] = None
    schedule_confirmed: bool = False
    court: Optional[str] = None
    # The venue's name when it is one the app knows; `court` is the free text.
    venue_name: Optional[str] = None
    duration_minutes: Optional[int] = None
    player1: MemberOut
    player2: MemberOut
    # The whole court, read straight off the match's own side1/side2
    # properties. player1/player2 above name ONE player from
    # each side, which is all a singles match has but only half of a doubles
    # one — a screen that asked them which match was the viewer's found none
    # of a partner's own matches. These are deliberately viewer-independent:
    # side one is always the player1 side, so it lines up with how sets and
    # scores are stored, and the client picks its own side by looking for
    # itself in side1.
    is_doubles: bool = False
    side1: list[PairPlayerOut] = []
    side2: list[PairPlayerOut] = []
    # "Cohen/Levi" in doubles, the one full name in singles.
    side1_label: str = ""
    side2_label: str = ""
    player1_score: Optional[int]
    player2_score: Optional[int]
    sets: Optional[list[SetScore]] = None
    round_number: Optional[int] = None
    status: MatchStatus
    created_at: UtcDatetime
    played_at: Optional[UtcDatetime]
    reported_by: Optional[int] = None
    confirmed_by: Optional[int] = None
    confirmed_at: Optional[UtcDatetime] = None
    auto_confirm_at: Optional[UtcDatetime] = None
    corrected_by: Optional[int] = None
    corrected_sets: Optional[list[SetScore]] = None
    dispute_note: Optional[str] = None
    disputed_at: Optional[UtcDatetime] = None
    void_reason: Optional[str] = None
    time_options_count: int = 0

    class Config:
        from_attributes = True


class NextMatchEntry(BaseModel):
    kind: MatchKind = MatchKind.league
    sport_id: Optional[int] = None
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    schedule_started_at: Optional[UtcDatetime] = None
    best_of: int = 3
    invite_status: Optional[FriendlyInviteStatus] = None
    match: MatchOut


class OpenItemOut(BaseModel):
    """One row for needsyou112a.md's "what needs you" screen — see
    routers/leagues.py list_open_items for how `type` is decided and how
    old_rank/new_rank (the "confirming this drops/moves you #X -> #Y"
    context) are computed."""

    type: str  # "confirm" | "report" | "proposed" | "waiting"
    kind: MatchKind = MatchKind.league
    sport_id: Optional[int] = None
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    schedule_started_at: Optional[UtcDatetime] = None
    round_length_days: int = 7
    best_of: int = 3
    old_rank: Optional[int] = None
    new_rank: Optional[int] = None
    members_total: Optional[int] = None
    match: MatchOut


class OpenItemsOut(BaseModel):
    items: list[OpenItemOut]
    scheduled_count: int = 0


class FriendlyInviteCreate(BaseModel):
    opponent_id: int
    sport_id: int
    # The invitation and its time are now sent together, and the propose call
    # is what tells the opponent. Set while that pair is in flight so they
    # aren't pinged about an invitation with no time in it.
    defer_notification: bool = False


class FriendlyScoreUpdate(BaseModel):
    sets: list[SetScore]
    require_confirmation: bool = True

    @field_validator("sets")
    @classmethod
    def _validate_sets(cls, sets: list[SetScore]) -> list[SetScore]:
        return _validate_submitted_sets(sets)


class FriendlyPlayerOut(BaseModel):
    id: int
    name: str
    wins: int
    losses: int
    shared_leagues: int
    last_played_at: Optional[UtcDatetime] = None
    # Two people can share a name, and the row used to carry nothing else —
    # so the only way to tell them apart was to invite one and find out.
    photo_url: Optional[str] = None
    level: Optional[float] = None
    provisional: bool = False
    area: Optional[str] = None
    area_en: Optional[str] = None


class PairOut(BaseModel):
    id: int
    sport_id: int
    status: PairStatus
    # None until the pair is accepted, and for a pair whose members had no
    # level to seed it from.
    level: Optional[float] = None
    provisional: bool = True
    matches_played: int = 0
    partner: PairPlayerOut
    # Which way a pending invitation points: waiting on them, or on me.
    proposed_by_me: bool
    created_at: Optional[UtcDatetime] = None
    accepted_at: Optional[UtcDatetime] = None
    # How many things in this pair are waiting on this player. The switcher is
    # a lens, so the pair you are not looking through would go quiet; this is
    # what puts a dot on the switcher instead of losing it.
    needs_you: int = 0


class PairMemberOut(BaseModel):
    """One half of a pair, with their OWN level — the number that is not the
    pair's. A padel player has both, and they move together: winning as a pair
    lifts the personal rating too."""

    id: int
    name: str
    photo_url: Optional[str] = None
    level: Optional[float] = None
    provisional: bool = True


class PairLeagueOut(BaseModel):
    id: int
    name: str
    rank: Optional[int] = None
    teams: int = 0
    wins: int = 0
    losses: int = 0


class PairMatchOut(BaseModel):
    id: int
    status: MatchStatus
    played_at: Optional[UtcDatetime] = None
    scheduled_at: Optional[UtcDatetime] = None
    league_name: Optional[str] = None
    round_number: Optional[int] = None
    opponent_label: str = ""
    # The score written from this pair's side, whichever side it played on.
    sets: Optional[list[SetScore]] = None
    won: Optional[bool] = None


class PairDetailOut(BaseModel):
    """A pair's own world: its rating, its record, its leagues and its matches.

    The same page for both members — it is the pair's record, not either
    player's — with both personal levels on it so the two numbers can be read
    against each other.
    """

    id: int
    sport_id: int
    sport_name: str = ""
    status: PairStatus
    label: str = ""
    level: Optional[float] = None
    provisional: bool = True
    matches_played: int = 0
    created_at: Optional[UtcDatetime] = None
    accepted_at: Optional[UtcDatetime] = None
    members: list[PairMemberOut] = []
    wins: int = 0
    losses: int = 0
    leagues: list[PairLeagueOut] = []
    matches: list[PairMatchOut] = []


class PairCandidateOut(BaseModel):
    user: PairPlayerOut
    # None for somebody who has not answered this sport's questionnaire — they
    # are still invitable, and `rated` is what the screen reads to say so.
    level: Optional[float] = None
    rated: bool = True
    provisional: bool = False
    same_area: bool = False
    level_gap: Optional[float] = None


class OpenGameCreate(BaseModel):
    sport_id: int
    starts_at: datetime
    duration_minutes: Optional[int] = Field(default=90, ge=30, le=300)
    venue_id: Optional[int] = None
    court: Optional[str] = Field(default=None, max_length=120)
    level_min: Optional[float] = None
    level_max: Optional[float] = None
    # None means "whatever the sport usually is", which is what the screen
    # sends; a game that wants to say otherwise says so.
    is_doubles: Optional[bool] = None


class OpenGameOut(BaseModel):
    id: int
    sport_id: int
    starts_at: UtcDatetime
    duration_minutes: Optional[int] = None
    venue_name: Optional[str] = None
    court: Optional[str] = None
    # What the row prints as the place: the venue's name, or the free text.
    where: str = ""
    # 203b — the carousel card is mostly a picture of the court. The photo
    # when the venue has one, otherwise the surface, which colours the drawn
    # one. Flat rather than a nested VenueOut: the card wants a picture and a
    # colour, not a venue.
    venue_image_url: Optional[str] = None
    venue_surface: Optional[str] = None
    # 213a — a game's city is its venue's city; it has none of its own,
    # because the court cannot move. Both names travel, so the list can be
    # read and filtered in either language without a second request.
    city_id: Optional[int] = None
    city_name: Optional[str] = None
    city_name_en: Optional[str] = None
    level_min: float
    level_max: float
    is_doubles: bool = False
    slots: int
    seats_taken: int
    seats_left: int
    # Derived from the two above, never stored — see the model.
    is_full: bool
    created_by: int
    creator_name: str = ""
    # 194a titles the card with whoever opened it — one name in singles, both
    # halves of the opener's pair in doubles. Sent explicitly rather than left
    # to the client to guess from the order of `players`.
    host_names: list[str] = []
    players: list[PairPlayerOut] = []
    # Whether the viewer is already in it, and whether they could be.
    mine: bool = False
    joined: bool = False
    # Empty when the viewer can join. Otherwise why they cannot, in their own
    # words, because the row shows the reason rather than hiding the game.
    blocked_reason: Optional[str] = None
    # Set once the game filled and became a match, so the screen can send the
    # player to it.
    match_id: Optional[int] = None


class LeagueInviteLinkOut(BaseModel):
    token: str


class LeagueInviteLinkInfoOut(BaseModel):
    league_id: int
    league_name: str
    sport_id: int
    sport_name: str
    is_doubles: bool = False
    joined: int = 0
    capacity: Optional[int] = None
    level_min: float
    level_max: float
    inviter_name: str = ""
    # Why this player cannot take it up, if they cannot.
    is_member: bool = False
    is_full: bool = False
    revoked: bool = False


class LeagueInviteCandidateOut(BaseModel):
    """Somebody who could be asked into this league, and whether they already
    have been. Carries the level so the inviter can see who actually fits."""

    user: MemberOut
    level: Optional[float] = None
    rated: bool = True
    same_area: bool = False
    # pending | accepted | declined, or null when nobody has asked them yet.
    invite_status: Optional[str] = None


class LeagueInviteCreate(BaseModel):
    user_id: int


class LeagueInvitationOut(BaseModel):
    """An invitation as the person being asked sees it."""

    id: int
    league_id: int
    league_name: str
    sport_id: int
    sport_name: str = ""
    is_doubles: bool = False
    inviter_name: str = ""
    members: int = 0
    capacity: Optional[int] = None
    level_min: float = RATING_MIN
    level_max: float = RATING_MAX
    created_at: Optional[UtcDatetime] = None


# ---- Safety: report & block ------------------------------------------------


class ReportCreate(BaseModel):
    reported_id: int
    # no_show | abusive | fake_score | fake_profile | other
    reason: str
    details: Optional[str] = Field(default=None, max_length=500)
    match_id: Optional[int] = None


class BlockCreate(BaseModel):
    user_id: int


class BlockedPlayerOut(BaseModel):
    user: MemberOut
    created_at: Optional[UtcDatetime] = None


class ReportRowOut(BaseModel):
    """One reported player on the admin list — not one report. Somebody with
    four reports is one person to look at, not four rows to read."""

    user: MemberOut
    reports: int = 1
    reporters: int = 1
    needs_review: bool = False
    latest_reason: str = ""
    latest_reporter: str = ""
    latest_at: Optional[UtcDatetime] = None
    # On the resolved tab: what was decided, and when.
    outcome: Optional[str] = None
    resolved_at: Optional[UtcDatetime] = None


class ReportsListOut(BaseModel):
    rows: list[ReportRowOut] = []
    open_count: int = 0
    oldest_at: Optional[UtcDatetime] = None


class ReportDetailItemOut(BaseModel):
    id: int
    reason: str
    details: Optional[str] = None
    reporter_name: str = ""
    created_at: Optional[UtcDatetime] = None
    status: str = "open"
    match_id: Optional[int] = None
    league_name: Optional[str] = None
    round_number: Optional[int] = None
    # For a faked-score report: the result as it stands, and who entered it.
    match_score: Optional[str] = None
    match_reported_by: Optional[str] = None


class ReportDetailOut(BaseModel):
    user: MemberOut
    joined_at: Optional[UtcDatetime] = None
    open_reports: int = 0
    reporters: int = 0
    needs_review: bool = False
    suspended_until: Optional[UtcDatetime] = None
    banned: bool = False
    current: list[ReportDetailItemOut] = []
    earlier: list[ReportDetailItemOut] = []


class ReportActionIn(BaseModel):
    # dismiss | warn | suspend | ban
    action: str
    note: Optional[str] = Field(default=None, max_length=500)


class PairInviteLinkCreate(BaseModel):
    sport_id: int


class PairInviteLinkOut(BaseModel):
    token: str


class PairInviteLinkInfoOut(BaseModel):
    inviter_id: int
    inviter_name: str
    inviter_photo_url: Optional[str] = None
    sport_id: int
    sport_name: str
    used: bool = False
    is_mine: bool = False
    pair_id: Optional[int] = None


class PairCreate(BaseModel):
    sport_id: int
    partner_id: int


class FriendlyInviteLinkCreate(BaseModel):
    sport_id: int


class FriendlyInviteLinkOut(BaseModel):
    token: str


class FriendlyInviteLinkInfoOut(BaseModel):
    """What an invite link is, without spending it. The screen that opens a
    link needs to tell "your friend Omer invited you" from "this is your own
    link" from "already used" before it redeems anything."""

    inviter_id: int
    inviter_name: str
    inviter_photo_url: Optional[str] = None
    sport_id: int
    sport_name: str
    used: bool = False
    is_mine: bool = False
    match_id: Optional[int] = None


class StandingSideOut(BaseModel):
    """Who a standings row is about. A singles row is one player; a doubles
    row is a pair, and `name` is how the table prints it — "Ben Yossef/Cohen"."""

    pair_id: Optional[int] = None
    name: str
    players: list[PairPlayerOut] = []


class StandingRow(BaseModel):
    # None on a doubles row, where the side is a pair rather than a person.
    user: Optional[MemberOut] = None
    side: Optional[StandingSideOut] = None
    played: int
    wins: int
    losses: int
    points: int
    rank_delta: Optional[int] = None
    level: Optional[float] = None
    provisional: Optional[bool] = None


class HeadToHeadMatch(BaseModel):
    id: int
    kind: MatchKind = MatchKind.league
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    round_number: Optional[int] = None
    my_score: int
    opponent_score: int
    sets: Optional[list[SetScore]] = None
    played_at: Optional[UtcDatetime]


class HeadToHeadOut(BaseModel):
    opponent: MemberOut
    wins: int
    losses: int
    matches: list[HeadToHeadMatch]


class RatingAnswers(BaseModel):
    q1: int
    q2: int
    q3: int
    # Standard path (q3 != competitive option): q4 + q5 + q6 required, venue unused.
    # Competitive path (q3 == competitive option): venue required, q4/q5/q6 unused.
    q4: Optional[int] = None
    q5: Optional[int] = None
    q6: Optional[int] = None
    venue: Optional[int] = None


class PlayerRatingOut(BaseModel):
    sport_id: int
    level: float
    provisional: bool
    rated_matches: int
    finalized_at: Optional[UtcDatetime] = None

    class Config:
        from_attributes = True


class RatingRetakeOut(BaseModel):
    level: float
    band: str
    provisional: bool


class RatingHistorySample(BaseModel):
    month: str
    level: float


class RatingHistoryOut(BaseModel):
    samples: list[RatingHistorySample]
    current: float
    current_level: float
    provisional: bool
    matches_played: int


class LeagueLevelOption(BaseModel):
    id: int
    name: str
    level_min: float
    level_max: float
    open_spots: bool


class RatingResultOut(BaseModel):
    level: float
    band: str
    provisional: bool
    in_range: bool
    league_id: int
    league_name: str
    league_level_min: float
    league_level_max: float
    other_leagues: list[LeagueLevelOption] = []


class RatingCheckOut(BaseModel):
    has_rating: bool
    result: Optional[RatingResultOut] = None


class RankingsPlayerOut(BaseModel):
    id: int
    rank: int
    display_name: str
    photo_url: Optional[str] = None
    ntrp: float
    wins: int
    losses: int
    win_pct: int


class RankingsMeOut(BaseModel):
    rank: Optional[int] = None
    display_name: str
    ntrp: Optional[float] = None
    wins: int
    losses: int
    win_pct: int = 0
    matches_played: int


class RankingsOut(BaseModel):
    total: int
    me: RankingsMeOut
    players: list[RankingsPlayerOut]
    next_cursor: Optional[str] = None
    min_matches: int


class SharedLeagueOut(BaseModel):
    id: int
    name: str
    my_rank: Optional[int] = None
    opponent_rank: Optional[int] = None
    member_count: int


class PlayerProfileOut(BaseModel):
    id: int
    name: str
    photo_url: Optional[str] = None
    joined_at: UtcDatetime
    league_count: int
    ntrp: Optional[float] = None
    rank: Optional[int] = None
    total_players: int
    wins: int
    losses: int
    streak: int
    streak_won: Optional[bool] = None
    shared_leagues: list[SharedLeagueOut] = []
    # Safety. `unavailable` is a page with nothing on it but the name: either
    # of us blocked the other, so neither sees the other's record. `i_blocked`
    # separates the two cases, because only one of them can be undone here.
    unavailable: bool = False
    i_blocked: bool = False


class ResultPrediction(BaseModel):
    my_wins_before: int
    my_losses_before: int
    my_wins_after: int
    my_losses_after: int
    my_rank_before: Optional[int] = None
    my_rank_after: Optional[int] = None
    my_points_before: int = 0
    my_points_after: int = 0
    h2h_wins_before: int = 0
    h2h_losses_before: int = 0
    h2h_wins_after: int = 0
    h2h_losses_after: int = 0


class BusyWindowOut(BaseModel):
    """A slot one of the two players already has a confirmed match in, so the
    propose screen can grey it out instead of letting the server reject the
    pick after the fact."""

    start: UtcDatetime
    end: UtcDatetime
    whose: str  # me | opponent | both


class VenueOut(BaseModel):
    id: int
    name: str
    area: Optional[str] = None
    sport_id: Optional[int] = None
    sport_name: Optional[str] = None
    booking_url: Optional[str] = None
    city_id: Optional[int] = None
    # Path to the picture endpoint, or None — never the image itself.
    image_url: Optional[str] = None
    # hard | clay | grass, or None. Only picks the colour of the court a card
    # draws when there is no photograph, so None is no worse than a wrong one.
    surface: Optional[str] = None

    class Config:
        from_attributes = True


class VenueIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    area: Optional[str] = Field(default=None, max_length=120)
    # None means the venue hosts any sport.
    sport_id: Optional[int] = None
    city_id: Optional[int] = None
    booking_url: Optional[str] = Field(default=None, max_length=500)
    surface: Optional[str] = Field(default=None, max_length=10)
    # The picture is not part of the form: it has its own endpoint, because it
    # needs a venue id to belong to and is sent as its own request.


class VenueImageIn(BaseModel):
    """A data: URL, already scaled down by the browser that sent it."""

    data_url: str


class MatchCostIn(BaseModel):
    # A court, not a car. Anything outside this is a typo.
    amount: float = Field(gt=0, le=5000)


class MatchMessageOut(BaseModel):
    id: int
    sender_id: int
    sender_name: str = ""
    sender_photo_url: Optional[str] = None
    body: str
    created_at: UtcDatetime
    mine: bool = False


class MatchMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class MatchChatOut(BaseModel):
    """The conversation plus who it is with, so the screen needs one call."""

    match_id: int
    # None in doubles, where there are two of them: the header reads
    # opponent_label there, and `opponents` carries both for the avatars.
    opponent: Optional[MemberOut] = None
    opponent_label: str = ""
    opponents: list[PairPlayerOut] = []
    can_send: bool = True
    # Null while nothing is agreed. The screen opens straight from "invitation
    # accepted", where sorting a time is the whole reason it opened, so it has
    # to know whether that is still owed.
    scheduled_at: Optional[UtcDatetime] = None
    messages: list[MatchMessageOut] = []


class FriendlyDraftOut(BaseModel):
    """Everything the propose screen needs for a friendly that doesn't exist
    yet. The match is created only once a time has actually been picked, so
    until then there is no match id to hang this off."""

    opponent: MemberOut
    busy_windows: list[BusyWindowOut] = []
    conflict_gap_minutes: int = 60


class MatchDetailOut(BaseModel):
    id: int
    kind: MatchKind
    # One person, because a singles match has one. A doubles match sets
    # is_doubles and fills opponents/teammate/opponent_label instead; the
    # screen reads those and leaves this alone.
    opponent: Optional[MemberOut] = None
    is_doubles: bool = False
    opponent_label: str = ""
    opponents: list[PairPlayerOut] = []
    teammate: Optional[PairPlayerOut] = None
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    round_number: Optional[int] = None
    schedule_started_at: Optional[UtcDatetime] = None
    round_length_days: Optional[int] = None
    status: str
    scheduled_at: Optional[UtcDatetime] = None
    scheduled_by: Optional[int] = None
    schedule_proposed_at: Optional[UtcDatetime] = None
    court: Optional[str] = None
    default_court: Optional[str] = None
    duration_minutes: Optional[int] = None
    max_sets: int = 3
    # Which side of the match the viewer is, so a score form on this screen can
    # send sets in the match's own player1/player2 orientation.
    i_am_player1: bool = True
    my_ntrp: Optional[float] = None
    opponent_ntrp: Optional[float] = None
    h2h_wins: int = 0
    h2h_losses: int = 0
    last_match_sets: Optional[list[SetScore]] = None
    result_status: Optional[str] = None
    reported_by: Optional[int] = None
    confirmed_by: Optional[int] = None
    reported_sets: Optional[list[SetScore]] = None
    corrected_by: Optional[int] = None
    corrected_sets: Optional[list[SetScore]] = None
    dispute_note: Optional[str] = None
    disputed_at: Optional[UtcDatetime] = None
    void_reason: Optional[str] = None
    auto_confirm_at: Optional[UtcDatetime] = None
    reported_at: Optional[UtcDatetime] = None
    reminder_sent_at: Optional[UtcDatetime] = None
    # False once the round has closed or the match was decided — the report
    # can't be edited any more (match-pending-confirm-159a).
    can_edit: bool = True
    prediction: Optional[ResultPrediction] = None
    time_options: list[MatchTimeOptionOut] = []
    busy_windows: list[BusyWindowOut] = []
    conflict_gap_minutes: int = 60
    # Messages from the opponent since this viewer last opened the chat.
    unread_messages: int = 0
    # A friendly nobody has accepted yet has nothing to arrange: the screen
    # asks for the invitation first.
    invite_status: Optional[str] = None
    # Who sent the invitation, so the screen knows which side of it to show.
    invited_by: Optional[int] = None
    # Where they are playing, and how to book it.
    venue: Optional[VenueOut] = None


class HomeWeekLastMeetingOut(BaseModel):
    """203b — the last time these two played each other, for the next match
    card's "you won last time" line. Absent when they never have, which the
    card says instead ("first time playing each other")."""

    won: Optional[bool] = None
    played_at: Optional[UtcDatetime] = None
    score: Optional[str] = None


class HomeWeekMatchOut(BaseModel):
    id: int
    opponent_name: str
    opponent_photo_url: Optional[str] = None
    # Who the opponent is, when there is exactly one of them — the 203b card
    # stacks two faces, so it needs a person and not only a label.
    opponent_id: Optional[int] = None
    # Which of my pairs this match is: the partner's name, in a sport played
    # in pairs. A player with two partners sees both pairs' matches in one
    # list, so the row has to say which world it belongs to.
    partner_name: Optional[str] = None
    # The other side, one name per player. `opponent_name` joins them into a
    # single label ("Cohen/Levi"), which is a row's worth — the padel home
    # card stacks the two of them on their own lines and wants first names,
    # so it needs the people and not the label.
    opponent_names: list[str] = []
    league_name: Optional[str] = None
    round: Optional[int] = None
    # Null when no time is agreed — the card shows its "no date" column.
    scheduled_at: Optional[UtcDatetime] = None
    state: str
    # Where it is being played, once that is settled — the card is the only
    # place most players look before leaving the house.
    place: Optional[str] = None
    # Only for the "not_played" state: what actually happened to the match.
    note: Optional[str] = None
    # 203b — the next match card is mostly a picture of the court, so it needs
    # the venue itself and not only the line of text `place` prints.
    venue: Optional[VenueOut] = None
    last_meeting: Optional[HomeWeekLastMeetingOut] = None
    # 205a — the Play screen groups by day and prints "Round 1 · ends Sat",
    # so a row has to know when its round closes. Null for a friendly, which
    # has no round to close.
    round_ends_at: Optional[UtcDatetime] = None
    # And when it opens. Every round ends on a Saturday, so the closing date
    # alone cannot tell a round being played now from one three weeks out —
    # which is how two matches in rounds nobody had reached yet ended up
    # under "not scheduled", both saying "ends SAT".
    round_starts_at: Optional[UtcDatetime] = None


class RescheduleRoundOptionOut(BaseModel):
    """One round a voided match can be moved into."""

    number: int
    starts_at: Optional[UtcDatetime] = None
    ends_at: Optional[UtcDatetime] = None
    # How many other matches the viewer already has waiting in that round, so
    # the picker can say what it is adding to.
    my_matches: int = 0


class RescheduleRoundsOut(BaseModel):
    current_round: Optional[int] = None
    original_round: Optional[int] = None
    options: list[RescheduleRoundOptionOut] = []


class RescheduleRoundRequest(BaseModel):
    round_number: int


class HomeWeekInviteOut(BaseModel):
    id: int
    from_name: str
    from_level: Optional[float] = None
    proposed_at: Optional[UtcDatetime] = None
    created_at: Optional[UtcDatetime] = None


class HomeWeekLeagueOut(BaseModel):
    id: int
    name: str
    position: Optional[int] = None
    size: Optional[int] = None
    round: Optional[int] = None


class HomeWeekRoundOut(BaseModel):
    number: int
    ends_at: UtcDatetime


class HomeWeekLastMatchOut(BaseModel):
    """home-week-empty-170a — the one result the empty week has to show."""

    opponent_name: str
    my_sets: list[SetScore] = []
    won: Optional[bool] = None
    round: Optional[int] = None
    league_name: Optional[str] = None
    played_at: Optional[UtcDatetime] = None
    ntrp_delta: Optional[float] = None


class HomeWeekOut(BaseModel):
    """home-week-168a — the whole home screen in one payload."""

    matches: list[HomeWeekMatchOut] = []
    invites: list[HomeWeekInviteOut] = []
    leagues: list[HomeWeekLeagueOut] = []
    round: Optional[HomeWeekRoundOut] = None
    # 170a, for the week with nothing in it: when the soonest round across all
    # the player's leagues opens, who they could play meanwhile, and the last
    # result they have.
    next_round_starts_at: Optional[UtcDatetime] = None
    players_near_level: int = 0
    my_level: Optional[float] = None
    last_match: Optional[HomeWeekLastMatchOut] = None
    # 203b — what the greeting says under the name. A streak is only a streak
    # from two, so 0 and 1 both mean "no streak worth mentioning".
    matches_this_week: int = 0
    win_streak: int = 0


class OpenMatchItemOut(BaseModel):
    """One unsettled match on the open-matches screen (open-matches-156a).
    `body` is the finished sentence from the spec's wording table; the only
    thing the client fills in is {score}, which has to be an isolated LTR mono
    run inside the Hebrew."""

    match_id: int
    opponent_name: str
    opponent_photo_url: Optional[str] = None
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    round: Optional[int] = None
    # What a row needs to take a report without leaving the screen.
    i_am_player1: bool = True
    max_sets: int = 3
    played_on: Optional[UtcDatetime] = None
    state: str
    score: Optional[str] = None
    my_score: Optional[str] = None
    their_score: Optional[str] = None
    body: str
    reminder_sent_at: Optional[UtcDatetime] = None
    days_waiting: Optional[int] = None


class OpenMatchesOut(BaseModel):
    waiting_on_you: list[OpenMatchItemOut] = []
    waiting_on_them: list[OpenMatchItemOut] = []


class NotificationItemOut(BaseModel):
    """One row on the notifications screen. `body` is a finished sentence; the
    only things the client fills in are the {time} and {score} placeholders,
    because those have to be formatted in the *viewer's* timezone and rendered
    as isolated LTR mono runs inside the Hebrew sentence."""

    id: str
    type: str
    actor_name: Optional[str] = None
    league_id: Optional[int] = None
    match_id: Optional[int] = None
    body: str
    # The English wording for the derived cards. The stored update log has no
    # translation — like the push notifications it mirrors, it is Hebrew.
    body_en: Optional[str] = None
    time: Optional[UtcDatetime] = None
    score: Optional[str] = None
    count: Optional[int] = None
    created_at: UtcDatetime
    read_at: Optional[UtcDatetime] = None


class NotificationsOut(BaseModel):
    action_required: list[NotificationItemOut] = []
    updates: list[NotificationItemOut] = []
    unread_count: int = 0


class MarkNotificationsReadRequest(BaseModel):
    ids: list[str] = []


class OpsFlaggedLeague(BaseModel):
    league_id: int
    league_name: str
    flag: str  # stalled | never_started | voided
    round_number: Optional[int] = None
    round_length_days: Optional[int] = None
    schedule_started_at: Optional[UtcDatetime] = None
    created_at: UtcDatetime
    member_count: int
    capacity: Optional[int] = None
    round_matches_total: int = 0
    round_matches_played: int = 0
    league_matches_total: int = 0
    voided_count: int = 0
    same_pair_voided: bool = False


class OpsHealthyLeague(BaseModel):
    league_id: int
    league_name: str
    round_number: Optional[int] = None
    round_length_days: Optional[int] = None
    schedule_started_at: Optional[UtcDatetime] = None
    created_at: UtcDatetime
    member_count: int
    matches_total: int = 0
    matches_played: int = 0


class AdminUserLevel(BaseModel):
    sport_name: str
    level: float
    provisional: bool = False


class AdminUserRow(BaseModel):
    id: int
    name: str
    email: str
    photo_url: Optional[str] = None
    created_at: Optional[UtcDatetime] = None
    is_admin: bool = False
    intro_seen: bool = False
    leagues: int = 0
    matches_played: int = 0
    levels: list[AdminUserLevel] = []


class AdminLeagueRow(BaseModel):
    id: int
    name: str
    sport_name: str
    is_open: bool = False
    creator_name: str = ""
    member_count: int = 0
    capacity: Optional[int] = None
    level_min: Optional[float] = None
    level_max: Optional[float] = None
    created_at: Optional[UtcDatetime] = None
    starts_at: Optional[UtcDatetime] = None
    schedule_started_at: Optional[UtcDatetime] = None
    matches_total: int = 0
    matches_played: int = 0


class AdminDirectoryOut(BaseModel):
    """Everyone and every league, for the admin-only management screen."""

    users: list[AdminUserRow] = []
    leagues: list[AdminLeagueRow] = []


class OpsOverviewOut(BaseModel):
    range: str
    leagues_count: int
    players_count: int
    matches_count: int
    voided_count: int
    flagged: list[OpsFlaggedLeague]
    healthy: list[OpsHealthyLeague]


class ActivityItemOut(BaseModel):
    """One line of the "around you" feed (203b).

    Mostly flat on purpose: the row is a sentence, a face and a count, and
    every event type builds its sentence out of the same handful of fields
    rather than each bringing its own shape."""

    # 0 for a row the server assembled out of several events (the weekly
    # "N new players"), which is therefore not something you can clap at.
    id: int = 0
    type: str
    created_at: UtcDatetime
    actor_id: Optional[int] = None
    actor_name: Optional[str] = None
    actor_photo_url: Optional[str] = None
    target_name: Optional[str] = None
    league_id: Optional[int] = None
    league_name: Optional[str] = None
    match_id: Optional[int] = None
    open_game_id: Optional[int] = None
    # Whatever this kind of event needs to be readable: a score, a level, a
    # count. The client's copy for the type decides what it reads out of it.
    payload: dict = {}
    claps: int = 0
    i_clapped: bool = False
    # Only on an aggregated row: the faces to stack and how many there are in
    # total, which can be more than the faces.
    people: list[PairPlayerOut] = []
    count: int = 0


class ActivityClapOut(BaseModel):
    claps: int
    i_clapped: bool


class PlayersNearMeOut(BaseModel):
    """203b's feed, when there is not much in it — who else is around at the
    same level. A count and a few faces, never the list itself: this answers
    "is there anybody here", not "who"."""

    count: int = 0
    area: Optional[str] = None
    area_en: Optional[str] = None
    people: list[PairPlayerOut] = []


class CityOut(BaseModel):
    """One place on the fixed list, with how many open games are in it right
    now — which is the only thing that makes one suggestion better than
    another when somebody is typing."""

    id: int
    name_he: str
    name_en: str
    games: int = 0


class CitiesOut(BaseModel):
    cities: list[CityOut] = []
    # The city this player last looked at, and the few before it, so the
    # screen opens where they left off instead of asking again.
    selected_id: Optional[int] = None
    recent_ids: list[int] = []
    notify_open_games: bool = False
    notify_city_id: Optional[int] = None


class SelectCityRequest(BaseModel):
    # null clears the filter and shows every area again.
    city_id: Optional[int] = None


class OpenGameAlertRequest(BaseModel):
    enabled: bool
    # null means anywhere; otherwise only games in this city.
    city_id: Optional[int] = None
