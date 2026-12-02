import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../AuthContext.jsx";
import { useLanguage } from "../LanguageContext.jsx";
import { useOpenAction } from "../OpenActionContext.jsx";
import SetScoreForm from "../SetScoreForm.jsx";
import Avatar from "../Avatar.jsx";
import RatingQuestionnaire from "../RatingQuestionnaire.jsx";
import {
  UserPlusIcon,
  CalendarIcon,
  ChevronIcon,
  SettingsIcon,
  PlusIcon,
  SearchIcon,
  CheckIcon,
} from "../Icons.jsx";
import {
  formatSets,
  roundDueDateObj,
  nextSchedulePreview,
  matchScheduleState,
  scheduleRowStatus,
  formatWeekdayTime,
  activeRoundStatus,
  daysUntilOpen,
  isMyMatch,
  matchSides,
  monthName,
  weekdayName,
  standingIsMine,
  standingSide,
} from "../matchUtils.js";
import { SkeletonPageHeader, SkeletonHeroStat, SkeletonStandingsTable, SkeletonBar } from "../Skeleton.jsx";
import PageHelp from "../PageHelp.jsx";
import EmptyLine from "../EmptyLine.jsx";

// Sentence case, because the shared weekday/month labels are stored upper
// case for the mono screens and this page has no caps on it at all.
function sentenceCase(label) {
  const text = String(label ?? "");
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();
}

// "4th" in English, plain "4" everywhere else.
function placeLabel(rank, language) {
  if (rank == null) return "–";
  if (language !== "en") return String(rank);
  const teens = rank % 100;
  const suffix = teens >= 11 && teens <= 13 ? "th" : (["th", "st", "nd", "rd"][rank % 10] ?? "th");
  return `${rank}${suffix}`;
}

function shortDate(date, t) {
  return `${date.getDate()} ${sentenceCase(monthName(date, t))}`;
}

// A weekday is only a useful name for a day inside the coming week; past
// that, "Sat" could be any Saturday, so the date is the clearer answer.
function dayLabel(date, t) {
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const target = new Date(date);
  target.setHours(0, 0, 0, 0);
  const days = Math.round((target - start) / 86400000);
  return days >= 0 && days <= 7 ? sentenceCase(weekdayName(date, t)) : shortDate(date, t);
}

function groupMatchesByRound(matches) {
  const groups = new Map();
  for (const match of matches) {
    const key = match.round_number ?? "none";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(match);
  }
  const sortedKeys = [...groups.keys()].sort((a, b) => {
    if (a === "none") return 1;
    if (b === "none") return -1;
    return a - b;
  });
  return sortedKeys.map((round) => ({ round, matches: groups.get(round) }));
}

export default function LeagueDetail() {
  const { leagueId } = useParams();
  const { user } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { reload: reloadOpenAction } = useOpenAction();

  const [league, setLeague] = useState(null);
  const [members, setMembers] = useState([]);
  const [matches, setMatches] = useState([]);
  const [allMatches, setAllMatches] = useState([]);
  const [standings, setStandings] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [inviteToken, setInviteToken] = useState(null);
  const [inviteError, setInviteError] = useState("");
  const [inviteLoading, setInviteLoading] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [activeTab, setActiveTab] = useState("standings");
  const [selectedRound, setSelectedRound] = useState(null);
  const [ratingFlow, setRatingFlow] = useState(null); // { existingResult } | null
  const [myRatings, setMyRatings] = useState([]);
  const initialTabSet = useRef(false);

  const isMember = members.some((m) => m.id === user?.id);
  const myLevel = myRatings.find((r) => r.sport_id === league?.sport?.id)?.level ?? null;
  // Only a public league filters by level; a private one is joined by invite.
  const outOfRange =
    !!league?.is_open &&
    myLevel != null &&
    !(
      (league.level_min ?? 1.5) <= myLevel && myLevel <= (league.level_max ?? 7)
    );

  useEffect(() => {
    if (!user) return;
    api.myRatings().then(setMyRatings).catch(() => {});
  }, [user]);

  useEffect(() => {
    if (!league) return;
    if (!initialTabSet.current) {
      initialTabSet.current = true;
      const tabFromLink = searchParams.get("tab");
      if (tabFromLink === "matches" || tabFromLink === "standings") {
        setActiveTab(tabFromLink);
      } else if (isMember) {
        setActiveTab("stats");
      }
      return;
    }
    if (!isMember && activeTab === "stats") setActiveTab("standings");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [league, isMember]);

  async function loadAll() {
    try {
      const [leagueData, membersData, standingsData, allMatchesData] = await Promise.all([
        api.getLeague(leagueId),
        api.listMembers(leagueId),
        api.getStandings(leagueId),
        api.listAllMatches(leagueId),
      ]);
      setLeague(leagueData);
      setMembers(membersData);
      setStandings(standingsData);
      setAllMatches(allMatchesData);

      if (user) {
        const matchesData = await api.listMatches(leagueId);
        setMatches(matchesData);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    if (!/^\d+$/.test(leagueId)) {
      navigate("/leagues", { replace: true });
      return;
    }
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leagueId, user]);

  async function startJoinFlow() {
    setBusy(true);
    setError("");
    try {
      const check = await api.checkRating(leagueId);
      setRatingFlow({ existingResult: check.has_rating ? check.result : null });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleRatingJoined() {
    setRatingFlow(null);
    await loadAll();
  }


  async function handleShareWhatsApp() {
    setInviteError("");
    setInviteLoading(true);
    try {
      // A public league needs no token — the link is enough, and whoever opens
      // it joins from the league's own page if their level fits. A private one
      // is entered only through its invite link.
      let url = `${window.location.origin}/leagues/${leagueId}`;
      if (!league.is_open) {
        let token = inviteToken;
        if (!token) {
          const data = await api.createLeagueInviteLink(leagueId);
          token = data.token;
          setInviteToken(token);
        }
        url = `${window.location.origin}/leagues/invite/${token}`;
      }
      const message = t('בוא/י תצטרף/י לליגה "{name}" ב-Rally!\n{url}', { name: league.name, url });
      window.open(`https://wa.me/?text=${encodeURIComponent(message)}`, "_blank", "noopener,noreferrer");
    } catch (err) {
      setInviteError(err.message);
    } finally {
      setInviteLoading(false);
    }
  }

  async function handleGenerateSchedule() {
    setBusy(true);
    setError("");
    try {
      await api.generateSchedule(leagueId);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleReportScore(matchId, sets) {
    setBusy(true);
    setError("");
    try {
      await api.reportScore(leagueId, matchId, sets);
      await loadAll();
      reloadOpenAction();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleQuickConfirmSchedule(matchId) {
    setBusy(true);
    setError("");
    try {
      await api.confirmMatchSchedule(matchId);
      await loadAll();
      reloadOpenAction();
    } catch (err) {
      if (err.status === 409) {
        navigate(`/matches/${matchId}`);
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelSchedule(matchId) {
    setBusy(true);
    setError("");
    try {
      await api.declineMatchSchedule(matchId);
      await loadAll();
      reloadOpenAction();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelMatch(matchId) {
    setBusy(true);
    setError("");
    try {
      await api.cancelMatch(leagueId, matchId);
      await loadAll();
      reloadOpenAction();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const groupedRounds = groupMatchesByRound(allMatches);
  const existingRoundNumbers = groupedRounds.map((g) => g.round).filter((r) => r !== "none");
  const latestRound = existingRoundNumbers.length > 0 ? Math.max(...existingRoundNumbers) : null;
  const shownRound = selectedRound ?? latestRound;

  if (!league) {
    return (
      <div>
        <SkeletonPageHeader />
        <div className="section-tabs">
          <span className="section-tab active">{t("טבלה")}</span>
        </div>
        <SkeletonHeroStat />
        <div style={{ marginTop: 20 }}>
          <SkeletonStandingsTable />
        </div>
      </div>
    );
  }

  const isCreator = league.created_by === user?.id;
  const myStanding = standings.find((row) => standingIsMine(row, user?.id));
  const myWinRate =
    myStanding && myStanding.played > 0 ? Math.round((myStanding.wins / myStanding.played) * 100) : null;
  const myRankIndex = standings.findIndex((row) => standingIsMine(row, user?.id));
  const myRank = myRankIndex >= 0 ? myRankIndex + 1 : null;
  const roundsClosed = existingRoundNumbers.length;
  // 109c: standings rows exist (zeroed) for every member before anyone has
  // played — don't show a hero full of dashes for that, and don't show a
  // full standings table of zeros either (see the standings tab below).
  const myPlayedNone = !myStanding || myStanding.played === 0;
  const noResultsYet = standings.length > 0 && standings.every((row) => row.played === 0);
  const myRoundRows = allMatches
    .filter((m) => isMyMatch(m, user?.id))
    .filter((m) => m.round_number)
    .sort((a, b) => a.round_number - b.round_number)
    .map((m) => {
      const sides = matchSides(m, user?.id);
      const iAmPlayer1 = sides.iAmSide1;
      const mySets = iAmPlayer1
        ? m.sets
        : m.sets?.map((s) => ({ player1_games: s.player2_games, player2_games: s.player1_games }));
      const myScore = iAmPlayer1 ? m.player1_score : m.player2_score;
      const theirScore = iAmPlayer1 ? m.player2_score : m.player1_score;
      return {
        id: m.id,
        at: m.scheduled_at ? new Date(m.scheduled_at) : null,
        round: m.round_number,
        opponentName: sides.opponentLabel,
        status: m.status,
        mySets,
        won: m.status === "completed" && myScore > theirScore,
      };
    });
  const myCompletedRounds = myRoundRows.filter((r) => r.status === "completed");
  // The tab's own list: what I have played here, most recent first.
  const myPlayedList = [...myCompletedRounds].reverse();
  const myLastWon = myCompletedRounds.length ? myCompletedRounds[myCompletedRounds.length - 1].won : null;
  let myStreak = 0;
  for (let i = myCompletedRounds.length - 1; i >= 0 && myCompletedRounds[i].won === myLastWon; i--) {
    myStreak++;
  }
  const hasSchedule = allMatches.length > 0;
  const roundsCount = new Set(allMatches.map((m) => m.round_number).filter(Boolean)).size;
  const nextRound = roundsCount + 1;
  const { pairs: nextPairs, roundsToCreate } = nextSchedulePreview(members, allMatches);
  const isLatestRound = shownRound === latestRound;
  const shownRoundMatches = groupedRounds.find((g) => g.round === shownRound)?.matches || [];
  // My match leads the tab as its own block (149a); the list below is
  // everyone else's, which is also why FixtureRow gets no handlers there.
  const myShownMatch =
    shownRoundMatches.find((m) => isMyMatch(m, user?.id)) ?? null;
  const otherMatches = shownRoundMatches.filter((m) => m !== myShownMatch);
  const shownRoundDue = shownRound
    ? roundDueDateObj(league.schedule_started_at, shownRound, league.round_length_days || 7)
    : null;
  const prevRound = existingRoundNumbers.filter((r) => r < shownRound).sort((a, b) => b - a)[0] ?? null;
  const nextRoundNav = existingRoundNumbers.filter((r) => r > shownRound).sort((a, b) => a - b)[0] ?? null;
  const legacyMatches = allMatches.filter((m) => !m.round_number);

  const roundLengthDays = league.round_length_days || 7;
  const { round: headCurrentRound } = activeRoundStatus(
    league.schedule_started_at,
    roundLengthDays
  );
  // A league that opens later isn't in round 1 yet, whatever the arithmetic
  // says, so the header names the day instead of counting down inside a round
  // nobody can play in.
  const opensInDays = daysUntilOpen(league.starts_at);
  const opensOn = league.starts_at ? new Date(league.starts_at) : null;

  return (
    <div className="ld-page">
      <header className="ld-head">
        <div className="ld-head-nav">
          <Link to="/leagues" className="back-link">
            <ChevronIcon aria-hidden="true" />
            {t("ליגות")}
          </Link>
          <div className="page-title-actions">
            <PageHelp
              pageKey="leagueDetail"
              title="עמוד הליגה"
              text="כאן תראו את טבלת הדירוג, את המשחקים שלכם ושל שאר חברי הליגה, ואת הסטטיסטיקה האישית שלכם בליגה הזו."
            />
            {(isCreator || user?.is_admin || isMember) && (
              <Link to={`/leagues/${leagueId}/manage`} className="ld-head-settings" aria-label={t("הגדרות הליגה")}>
                <SettingsIcon aria-hidden="true" />
              </Link>
            )}
          </div>
        </div>

        <h1 className="ld-title">
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {league.name}
          </span>
        </h1>

        <div className="ld-meta" dir="ltr">
          {[
            ...(opensInDays !== null
              ? [
                  t("נפתחת ב-{date}", {
                    date: `${String(opensOn.getDate()).padStart(2, "0")}.${String(
                      opensOn.getMonth() + 1
                    ).padStart(2, "0")}`,
                  }),
                ]
              : [
                  // Days left used to sit here too; it now appears once, on the
                  // round row below, where the round it belongs to is named.
                  headCurrentRound !== null
                    ? t("מחזור {n} מתוך {total}", {
                        n: headCurrentRound,
                        total: Math.max(roundsCount, headCurrentRound),
                      })
                    : null,
                ]),
            t("{n} שחקנים", { n: members.length }),
          ]
            .filter(Boolean)
            .map((part, i) => (
              <span key={i} style={{ display: "contents" }}>
                {i > 0 && <span className="sep">·</span>}
                <span>{part}</span>
              </span>
            ))}
        </div>

        <nav className="ld-tabs">
          {isMember && (
            <button
              type="button"
              className={activeTab === "stats" ? "is-on" : ""}
              onClick={() => setActiveTab("stats")}
            >
              {sentenceCase(t("הסטטיסטיקה שלי"))}
            </button>
          )}
          <button
            type="button"
            className={activeTab === "standings" ? "is-on" : ""}
            onClick={() => setActiveTab("standings")}
          >
            {t("טבלה")}
          </button>
          <button
            type="button"
            className={activeTab === "matches" ? "is-on" : ""}
            onClick={() => setActiveTab("matches")}
          >
            {t("משחקים")}
          </button>
        </nav>
      </header>

      <div className="league-detail-actions">
        {/* A public league only takes players inside its level range, so say
            so here rather than offering a button that comes back refused. */}
        {!isMember && user && league.is_open && (
          outOfRange ? (
            <p className="muted">
              {t("הרמה שלך ({level}) מחוץ לטווח של הליגה הזו ({min}–{max}).", {
                level: myLevel.toFixed(1),
                min: (league.level_min ?? 1.5).toFixed(1),
                max: (league.level_max ?? 7).toFixed(1),
              })}
            </p>
          ) : (
            <button className="btn-primary" onClick={() => startJoinFlow()} disabled={busy}>
              {busy ? t("מצטרף...") : t("הצטרפות לליגה")}
            </button>
          )
        )}
        {!isMember && user && !league.is_open && (
          <p className="muted">
            {t("הליגה סגורה. כדי להצטרף צריך קישור הזמנה מאחד מחברי הליגה.")}
          </p>
        )}
      </div>

      {error && <p className="error">{t(error)}</p>}

      <div>
        {activeTab === "stats" && isMember && (
          <div className="my-stats">
            {myPlayedNone ? (
              /* Nothing to summarise yet, and nothing else belongs on this
                 tab — open matches live on Matches, where they are acted on. */
              <div className="msx-empty">
                <div className="msx-empty-title">{t("אין עדיין סטטיסטיקה")}</div>
                <p className="msx-empty-text">
                  {t("המקום, הניצחונות והמשחקים שלך יופיעו כאן אחרי המשחק הראשון.")}
                </p>
              </div>
            ) : (
              <>
                {/* The same card the Ranks page opens with, on league data. */}
                <div className="rk2-me rk2-me--static">
                  <span className="rk2-me-place">
                    <span className="rk2-me-label">{t("המקום שלך")}</span>
                    <span className="rk2-me-rank">
                      <b dir="ltr">{placeLabel(myRank, language)}</b>
                      <i dir="auto">{t("מתוך {n}", { n: members.length })}</i>
                    </span>
                  </span>
                  <span className="rk2-me-stats">
                    <span className="rk2-me-stat">
                      <b dir="ltr">{`${myStanding?.wins ?? 0}–${myStanding?.losses ?? 0}`}</b>
                      <i>W–L</i>
                    </span>
                    <span className="rk2-me-stat">
                      <b dir="ltr">{myStanding?.points ?? 0}</b>
                      <i>{sentenceCase(t("נקודות"))}</i>
                    </span>
                    <span className="rk2-me-stat">
                      <b dir="ltr">{myWinRate != null ? `${myWinRate}%` : "–"}</b>
                      <i>{sentenceCase(t("ניצחונות"))}</i>
                    </span>
                  </span>
                </div>

                <div className="msx-head">{t("המשחקים שלך")}</div>
                <div className="msx-list">
                  {myPlayedList.map((r) => (
                    <button
                      type="button"
                      key={r.id}
                      className="msx-row"
                      onClick={() => navigate(`/matches/${r.id}`)}
                    >
                      <span className={`msx-wl${r.won ? "" : " msx-wl--lost"}`}>
                        {r.won ? "W" : "L"}
                      </span>
                      <span className="msx-row-body">
                        <span className="msx-row-name">
                          {t("מול")}{" "}
                          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
                            {r.opponentName}
                          </span>
                        </span>
                        <span className="msx-row-sub" dir="ltr">
                          {[
                            sentenceCase(t("מחזור {n}", { n: r.round })),
                            r.at ? shortDate(r.at, t) : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </span>
                      <span className="msx-row-score" dir="ltr">
                        {formatSets(r.mySets)}
                      </span>
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {activeTab === "standings" && (
          <>
            {noResultsYet && (
              <EmptyLine sentence={t("אין עדיין תוצאות. הטבלה תיפתח אחרי המשחק הראשון.")} />
            )}
            {standings.length > 0 && !noResultsYet && (
              <div className="standings-panel">
                <div className="standings-panel-head">
                  <span />
                  <span />
                  <span />
                  <span>{t("מש׳")}</span>
                  <span>{t("מאזן")}</span>
                  <span>{t("נק׳")}</span>
                </div>

                {standings.map((row, index) => {
                  const rank = index + 1;
                  // A pair row is "mine" for both of its members.
                  const side = standingSide(row);
                  const isMe = standingIsMine(row, user?.id);
                  const isLeader = rank === 1;
                  const shortOfMatches = row.played < roundsClosed;
                  const cls =
                    `standings-tr${isMe ? " mine" : ""}${isLeader ? " leader" : ""}` +
                    (rank === 4 ? " zone-break" : "");
                  const body = (
                    <>
                      <span className="standings-td-rank" dir="ltr">
                        {rank}
                      </span>
                      <span className="standings-td-avatar">
                        {side.players.map((p) => (
                          <Avatar
                            key={p.id}
                            name={p.name}
                            photoUrl={p.photo_url}
                            size={side.one ? 30 : 22}
                          />
                        ))}
                      </span>
                      <span className="standings-td-name">{side.name}</span>
                      <span className={`standings-td-num${shortOfMatches ? " short" : ""}`} dir="ltr">
                        {row.played}
                      </span>
                      <span className="standings-td-num" dir="ltr">
                        {row.wins}-{row.losses}
                      </span>
                      <span className="standings-td-pts" dir="ltr">
                        {row.points}
                      </span>
                    </>
                  );

                  // A pair has no single profile to open, so its row stays a
                  // plain div like the viewer's own.
                  return isMe || !side.one ? (
                    <div className={cls} key={side.key}>
                      {body}
                    </div>
                  ) : (
                    <Link to={`/players/${side.one.id}`} className={cls} key={side.key}>
                      {body}
                    </Link>
                  );
                })}
              </div>
            )}

            {standings.length > 0 && !noResultsYet && (
              <p className="standings-hint">{t("הקשה על שחקן פותחת ראש בראש מולו")}</p>
            )}
          </>
        )}

        {activeTab === "matches" && (
          <div className="league-matches-tab">
            {!hasSchedule && (
              <div className="schedule-empty">
                <CalendarIcon className="schedule-empty-icon" aria-hidden="true" />
                <p className="schedule-empty-text">
                  {t("עדיין אין לוח משחקים. {n} השחקנים בליגה מחכים לשיבוץ.", { n: members.length })}
                </p>
              </div>
            )}
            {!hasSchedule && isCreator && (
              <>
                <button
                  type="button"
                  className="btn-create-schedule"
                  onClick={handleGenerateSchedule}
                  disabled={busy || nextPairs.length === 0}
                >
                  <PlusIcon aria-hidden="true" />
                  {busy ? t("יוצר...") : t("צור לוח משחקים")}
                </button>
                {nextPairs.length > 0 && (
                  <p className="schedule-create-caption">
                    {roundsToCreate > 1
                      ? t("ייווצרו {rounds} מחזורים · {count} משחקים", {
                          rounds: roundsToCreate,
                          count: nextPairs.length,
                        })
                      : t("ייווצר מחזור {n} · {count} משחקים", { n: nextRound, count: nextPairs.length })}
                  </p>
                )}
              </>
            )}

            {hasSchedule && shownRound !== null && (
              <>
                <div className="round-line">
                  <div className="round-line-nav">
                    <button
                      type="button"
                      className="round-arrow prev"
                      disabled={prevRound === null}
                      onClick={() => setSelectedRound(prevRound)}
                      aria-label={t("מחזור קודם")}
                    >
                      <ChevronIcon aria-hidden="true" />
                    </button>
                    <span className="round-line-num">
                      {sentenceCase(t("מחזור {n}", { n: shownRound }))}
                    </span>
                    <button
                      type="button"
                      className="round-arrow"
                      disabled={nextRoundNav === null}
                      onClick={() => setSelectedRound(nextRoundNav)}
                      aria-label={t("מחזור הבא")}
                    >
                      <ChevronIcon aria-hidden="true" />
                    </button>
                  </div>
                  {shownRoundDue && (
                    <span className="round-line-closes">
                      {shownRoundDue.getTime() >= Date.now()
                        ? t("נסגר {day}", { day: dayLabel(shownRoundDue, t) })
                        : t("הסתיים {date}", { date: shortDate(shownRoundDue, t) })}
                    </span>
                  )}
                </div>

                {shownRoundMatches.length === 0 ? (
                  <>
                    <p className="schedule-empty-text" style={{ marginTop: 18 }}>
                      {t("עוד לא נוצר לוח משחקים למחזור הזה")}
                    </p>
                    {isCreator && (
                      <button
                        type="button"
                        className="btn-create-schedule"
                        onClick={handleGenerateSchedule}
                        disabled={busy}
                      >
                        <PlusIcon aria-hidden="true" />
                        {busy ? t("יוצר...") : t("צור לוח משחקים")}
                      </button>
                    )}
                  </>
                ) : (
                  <>
                    {myShownMatch ? (
                      <MyMatchBlock
                        match={myShownMatch}
                        userId={user?.id}
                        busy={busy}
                        maxSets={league.best_of}
                        onSchedule={() => navigate(`/matches/${myShownMatch.id}`)}
                        onQuickConfirmSchedule={() => handleQuickConfirmSchedule(myShownMatch.id)}
                        onCancelSchedule={() => handleCancelSchedule(myShownMatch.id)}
                        onReport={(sets) => handleReportScore(myShownMatch.id, sets)}
                        onCancelMatch={() => handleCancelMatch(myShownMatch.id)}
                        onNeedsConfirm={() => navigate(`/matches/${myShownMatch.id}/confirm`)}
                      />
                    ) : (
                      <div className="lmx-mine lmx-mine--plain lmx-mine--bye">
                        {t("אתה לא משחק במחזור הזה")}
                      </div>
                    )}

                    {otherMatches.length > 0 && (
                      <>
                        <div className="lmx-rest-head">{t("שאר המחזור")}</div>
                        <div className="lmx-rest">
                          {otherMatches.map((match) => (
                            <OtherMatchRow key={match.id} match={match} />
                          ))}
                        </div>
                      </>
                    )}
                  </>
                )}

                {!isLatestRound && (
                  <button
                    type="button"
                    className="back-to-active-round"
                    onClick={() => setSelectedRound(null)}
                  >
                    {t("חזרה למחזור {n} ›", { n: latestRound })}
                  </button>
                )}

                <Link to={`/leagues/${leagueId}/rounds`} className="all-rounds-row">
                  <span>{t("כל המחזורים")}</span>
                  <span className="all-rounds-meta">
                    {t("{rounds} מחזורים · {games} משחקים", {
                      rounds: existingRoundNumbers.length,
                      games: allMatches.length,
                    })}
                  </span>
                  <ChevronIcon aria-hidden="true" />
                </Link>

                {legacyMatches.length > 0 && (
                  <div>
                    <div className="ms-label" style={{ marginTop: 24 }}>
                      {t("משחקים ללא מחזור")}
                    </div>
                    <div className="fixtures">
                      {legacyMatches.map((match) => (
                        <FixtureRow
                          key={match.id}
                          match={match}
                          userId={user?.id}
                          busy={busy}
                          isReporting={false}
                          onEditScore={(sets) => handleReportScore(match.id, sets)}
                          onNeedsConfirm={() => navigate(`/matches/${match.id}/confirm`)}
                          maxSets={league.best_of}
                        />
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>

      {inviteError && <p className="error">{t(inviteError)}</p>}

      {isMember && (
        <button
          type="button"
          className="invite-fab"
          onClick={() => setInviting(true)}
        >
          <UserPlusIcon aria-hidden="true" />
          {t("הזמן חבר לליגה")}
        </button>
      )}

      {inviting && (
        <InviteSheet
          leagueId={leagueId}
          onClose={() => setInviting(false)}
          onShareLink={handleShareWhatsApp}
          shareBusy={inviteLoading}
        />
      )}

      {ratingFlow && (
        <RatingQuestionnaire
          league={league}
          sportName={league.sport.name}
          existingResult={ratingFlow.existingResult}
          onClose={() => setRatingFlow(null)}
          onJoined={handleRatingJoined}
        />
      )}
    </div>
  );
}

// Asking somebody who is already on Rally. A link can only be ignored; this
// arrives with a name on it, in their notifications, and can be declined.
function InviteSheet({ leagueId, onClose, onShareLink, shareBusy }) {
  const { t } = useLanguage();
  const [query, setQuery] = useState("");
  const [people, setPeople] = useState(null);
  const [sent, setSent] = useState({});
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    const id = setTimeout(() => {
      api
        .leagueInviteCandidates(leagueId, query)
        .then((rows) => live && setPeople(rows))
        .catch((err) => live && setError(err.message));
    }, query ? 250 : 0);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [leagueId, query]);

  async function invite(person) {
    setBusyId(person.id);
    setError("");
    try {
      await api.invitePlayerToLeague(leagueId, person.id);
      setSent((cur) => ({ ...cur, [person.id]: true }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="confirm-sheet-overlay" onClick={onClose}>
      <div className="confirm-sheet inv-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-sheet-handle" />
        <div className="confirm-sheet-title">{t("הזמן חבר לליגה")}</div>

        <div className="inv-search">
          <SearchIcon className="inv-search-icon" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("חיפוש שחקן בשם")}
          />
        </div>

        {error && <p className="error">{t(error)}</p>}

        <div className="inv-list">
          {people == null && <SkeletonBar />}
          {people?.length === 0 && (
            <p className="inv-empty">{t("לא נמצא שחקן בשם הזה")}</p>
          )}
          {(people ?? []).map((row) => {
            const done = sent[row.user.id] || row.invite_status === "pending";
            return (
              <div className="inv-row" key={row.user.id} dir="ltr">
                <Avatar name={row.user.name} photoUrl={row.user.photo_url} size={34} />
                <span className="inv-row-body">
                  <span className="inv-row-name">
                    <bdi>{row.user.name}</bdi>
                  </span>
                  <span className="inv-row-sub">
                    {row.level != null
                      ? `NTRP ${row.level.toFixed(1)}`
                      : t("אין לו דירוג בענף הזה")}
                  </span>
                </span>
                {done ? (
                  <span className="inv-sent">
                    <CheckIcon aria-hidden="true" />
                    {t("נשלח")}
                  </span>
                ) : (
                  <button
                    type="button"
                    className="inv-btn"
                    onClick={() => invite(row.user)}
                    disabled={busyId === row.user.id}
                  >
                    {t("הזמן")}
                  </button>
                )}
              </div>
            );
          })}
        </div>

        {/* Whoever is not here yet can only be reached by a link. */}
        <button type="button" className="inv-share" onClick={onShareLink} disabled={shareBusy}>
          {shareBusy ? t("טוען...") : t("החבר שלי לא באפליקציה — שלח קישור")}
        </button>
      </div>
    </div>
  );
}

export function LeaveLeagueConfirmSheet({ busy, isCreator, onConfirm, onClose }) {
  const { t } = useLanguage();

  return (
    <div className="confirm-sheet-overlay" onClick={onClose}>
      <div className="confirm-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-sheet-handle" />
        <div className="confirm-sheet-title">{t("לצאת מהליגה?")}</div>
        <p className="add-round-subtitle">
          {isCreator
            ? t("תפסיק לשחק בה אבל תישאר מי שמנהל אותה — הגדרות, מחזורים ומחיקה נשארים אצלך.")
            : t("התוצאות שלך יישארו בטבלה עד סוף המחזור. כדי לחזור תצטרך הזמנה חדשה.")}
        </p>

        <div className="add-round-actions">
          <button
            type="button"
            className="confirm-sheet-btn-confirm confirm-sheet-btn-danger"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? t("יוצא...") : t("יציאה מהליגה")}
          </button>
          <button type="button" className="link-btn add-round-cancel" onClick={onClose}>
            {t("ביטול")}
          </button>
        </div>
      </div>
    </div>
  );
}

export function AddRoundConfirmSheet({ nextRound, roundsToCreate, pairs, dueDate, busy, onConfirm, onClose }) {
  const { t } = useLanguage();

  return (
    <div className="confirm-sheet-overlay" onClick={onClose}>
      <div className="confirm-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-sheet-handle" />
        <div className="confirm-sheet-title">
          {roundsToCreate > 1
            ? t("להוסיף {n} מחזורים?", { n: roundsToCreate })
            : t("להוסיף מחזור {n}?", { n: nextRound })}
        </div>
        <p className="add-round-subtitle">
          {t("{count} משחקים · לשחק עד {date}", { count: pairs.length, date: dueDate })}
        </p>

        <div className="add-round-pairs">
          {pairs.map(([p1, p2], i) => (
            <div className="add-round-pair-row" key={i}>
              <span>{p1.name}</span>
              <span className="add-round-vs">vs</span>
              <span>{p2.name}</span>
            </div>
          ))}
        </div>

        <div className="add-round-actions">
          <button type="button" className="confirm-sheet-btn-confirm" onClick={onConfirm} disabled={busy}>
            {busy ? t("מוסיף...") : t("הוסף מחזור")}
          </button>
          <button type="button" className="link-btn add-round-cancel" onClick={onClose}>
            {t("ביטול")}
          </button>
        </div>
      </div>
    </div>
  );
}


// The tag words themselves, translated where they are rendered.
const FX_STATUS_TAG = {
  no_time: "אין שעה",
  sent: "נשלחה הצעה",
  asked_you: "הציעו לך",
  set: "קבוע",
};

// 149a — my own match in the shown round, lifted out of the fixtures list into
// its own block at the top of the tab. Every action that used to live inside
// FixtureRow for `mine` rows lives here instead, which is why the list below
// renders FixtureRow with no handlers at all.
function MyMatchBlock({
  match,
  userId,
  busy,
  maxSets,
  onSchedule,
  onQuickConfirmSchedule,
  onCancelSchedule,
  onReport,
  onCancelMatch,
  onNeedsConfirm,
}) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [reporting, setReporting] = useState(false);
  const [editing, setEditing] = useState(false);

  const sides = matchSides(match, userId);
  const iAmPlayer1 = sides.iAmSide1;
  const mine = (sets) =>
    sets && !iAmPlayer1
      ? sets.map((s) => ({ player1_games: s.player2_games, player2_games: s.player1_games }))
      : sets;
  const rowStatus = scheduleRowStatus(match, userId);
  const scheduleState = matchScheduleState(match, userId);
  const inCorrectionRound = match.corrected_sets != null;
  const iNeedToConfirm =
    match.status === "pending_confirmation" &&
    (inCorrectionRound ? match.reported_by === userId : match.reported_by !== userId);

  if (reporting || editing) {
    return (
      <div className="mm-block">
        <SetScoreForm
          player1Name={matchSides(match, userId).side1Label}
          player2Name={matchSides(match, userId).side2Label}
          initialSets={editing ? match.sets : undefined}
          onSubmit={(sets) => {
            onReport(sets);
            setReporting(false);
            setEditing(false);
          }}
          onCancel={() => {
            setReporting(false);
            setEditing(false);
          }}
          onCancelMatch={reporting ? onCancelMatch : undefined}
          busy={busy}
          maxSets={maxSets}
          submitLabel={editing ? "עדכן תוצאה" : undefined}
        />
      </div>
    );
  }

  const at = match.scheduled_at ? new Date(match.scheduled_at) : null;
  const when = at ? formatWeekdayTime(at, t) : "";
  // "Sat 21 · 18:00 · Court 2" — the day as a name, because a round is a few
  // days long and the date alone makes you count.
  const dayPart = at ? `${sentenceCase(weekdayName(at, t))} ${at.getDate()}` : "";
  const timePart = at
    ? `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`
    : "";
  const whenLine = [dayPart, timePart, match.court].filter(Boolean).join(" · ");
  const playedLine = [dayPart, match.court].filter(Boolean).join(" · ");
  const claimSets = mine(match.corrected_sets ?? match.sets);
  const finalSets = mine(match.sets);
  const iWon =
    finalSets && finalSets.length > 0
      ? finalSets.filter((s) => s.player1_games > s.player2_games).length >
        finalSets.filter((s) => s.player2_games > s.player1_games).length
      : null;

  // One card, four shapes: a label, the line under the opponent's name, and
  // whatever is on the right — a button, a result, or nothing at all. It
  // glows while the match is still something I have to carry; once it is
  // played, or parked, it is a plain card like any other.
  let label = t("המשחק שלך");
  let sub = null;
  let action = null;
  let result = null;
  let plain = false;
  let onCard = null;
  let voided = false;

  if (match.status === "disputed" && match.void_reason === "not_played" && !match.corrected_sets) {
    // Voided, not disputed: say who reported it, whether the other side ever
    // answered, and offer the one thing still open — a new round for it.
    voided = true;
    plain = true;
    const iReported = match.reported_by === userId;
    const answered = match.confirmed_by != null;
    sub = [
      iReported ? t("דיווחת שהמשחק לא בוצע") : t("היריב דיווח שהמשחק לא בוצע"),
      answered
        ? iReported
          ? t("היריב אישר")
          : t("אישרת")
        : iReported
          ? t("לא הייתה תגובה מהיריב")
          : t("לא הגבת"),
      t("המשחק נחשב כלא בוצע"),
    ].join(" · ");
    action = (
      <button
        type="button"
        className="lmx-btn"
        onClick={() => navigate(`/matches/${match.id}/reschedule`)}
      >
        {t("תיאום במחזור אחר")}
      </button>
    );
  } else if (match.status === "disputed") {
    plain = true;
    sub = t("התוצאות לא תואמות · המשחק לא נספר");
    action = (
      <button type="button" className="lmx-btn lmx-btn--ghost" onClick={onNeedsConfirm}>
        {t("הצג")}
      </button>
    );
  } else if (match.status === "completed") {
    // Played: the score is the point of the card, so it takes the right side
    // and the card itself is what you press to correct it.
    plain = true;
    label = `${t("המשחק שלך")} · ${t("שוחק").toLowerCase()}`;
    sub = playedLine;
    onCard = () => setEditing(true);
    result = (
      <span className="lmx-result">
        <span className={`lmx-chip${iWon ? "" : " lmx-chip--lost"}`}>
          {iWon ? t("ניצחתי") : t("הפסדתי")}
        </span>
        <span className="lmx-score" dir="ltr">
          {formatSets(finalSets)}
        </span>
      </span>
    );
  } else if (match.status === "pending_confirmation") {
    if (iNeedToConfirm) {
      sub = t("היריב דיווח {score}", { score: formatSets(claimSets) });
      action = (
        <button type="button" className="lmx-btn" onClick={onNeedsConfirm}>
          {t("אשר תוצאה")}
        </button>
      );
    } else {
      plain = true;
      sub = t("דיווחת {score} · ממתין ליריב", { score: formatSets(claimSets) });
    }
  } else if (rowStatus === "no_time") {
    sub = t("עוד לא נקבעה שעה");
    action = (
      <button type="button" className="lmx-btn" onClick={onSchedule}>
        {t("קבעו זמן")}
      </button>
    );
  } else if (rowStatus === "sent") {
    sub = t("ממתין לאישור השעה שהצעת");
    action = (
      <button type="button" className="lmx-btn lmx-btn--ghost" onClick={onCancelSchedule} disabled={busy}>
        {t("בטל")}
      </button>
    );
  } else if (rowStatus === "asked_you") {
    sub = t("הציע לך {when}", { when });
    action = (
      <div className="lmx-actions">
        <button type="button" className="lmx-btn" onClick={onQuickConfirmSchedule} disabled={busy}>
          {t("אשר")}
        </button>
        <button type="button" className="lmx-link" onClick={onSchedule}>
          {t("שנה את הזמן")}
        </button>
      </div>
    );
  } else {
    sub = whenLine;
    if (scheduleState === "ready") {
      // The time has come and gone with no score on it.
      action = (
        <button type="button" className="lmx-btn" onClick={() => setReporting(true)}>
          {t("דווחו תוצאה")}
        </button>
      );
    } else {
      label = `${t("המשחק שלך")} · ${t("מאושר").toLowerCase()}`;
      action = (
        <button type="button" className="lmx-btn lmx-btn--ghost" onClick={onSchedule}>
          {t("החלף")}
        </button>
      );
    }
  }

  const Shell = onCard ? "button" : "div";
  return (
    <Shell
      {...(onCard ? { type: "button", onClick: onCard } : {})}
      className={`lmx-mine${plain ? " lmx-mine--plain" : ""}${voided ? " lmx-mine--void" : ""}`}
    >
      <div className={`lmx-mine-label${plain ? " lmx-mine-label--muted" : ""}`}>{label}</div>
      <div className="lmx-mine-row">
        {sides.opponent ? (
          <Avatar name={sides.opponent.name} photoUrl={sides.opponent.photo_url} size={40} />
        ) : (
          /* Doubles: both faces, since there is no single opponent. */
          <span className="lmx-faces">
            {sides.opponents.map((p) => (
              <Avatar key={p.id} name={p.name} photoUrl={p.photo_url} size={32} />
            ))}
          </span>
        )}
        <div className="lmx-mine-body">
          <div className="lmx-mine-name">
            <span dir="auto" style={{ unicodeBidi: "isolate" }}>
              {sides.opponentLabel}
            </span>
          </div>
          {sides.teammate && (
            <div className="lmx-mine-mate" dir="auto" style={{ unicodeBidi: "isolate" }}>
              {t("איתך")} {sides.teammate.name}
            </div>
          )}
          <div className="lmx-mine-sub">{sub}</div>
        </div>
        {result}
        {action}
      </div>
    </Shell>
  );
}

// Everyone else's match in the round: two names, and the one thing worth
// knowing about it — when it is, or how it went.
function OtherMatchRow({ match }) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const sides = matchSides(match, null);
  const at = match.scheduled_at ? new Date(match.scheduled_at) : null;

  let right = <span className="lmx-row-state">{t("אין שעה עדיין")}</span>;
  if (match.status === "completed") {
    right = (
      <span className="lmx-row-score" dir="ltr">
        {formatSets(match.sets)}
      </span>
    );
  } else if (at) {
    right = (
      <span className="lmx-row-when" dir="ltr">
        {`${sentenceCase(weekdayName(at, t))} ${String(at.getHours()).padStart(2, "0")}:${String(
          at.getMinutes()
        ).padStart(2, "0")}`}
      </span>
    );
  }

  return (
    <button type="button" className="lmx-row" onClick={() => navigate(`/matches/${match.id}`)}>
      <span className="lmx-row-names" dir="ltr">
        <span dir="auto" style={{ unicodeBidi: "isolate" }}>
          {sides.side1Label}
        </span>
        <span className="lmx-row-vs">vs</span>
        <span dir="auto" style={{ unicodeBidi: "isolate" }}>
          {sides.side2Label}
        </span>
      </span>
      {right}
    </button>
  );
}


function FixtureRow({
  match,
  userId,
  busy,
  isReporting,
  onStartReport,
  onQuickConfirmSchedule,
  onCancelSchedule,
  onSubmitScore,
  onCancelForm,
  onCancelMatch,
  onEditScore,
  onNeedsConfirm,
  maxSets,
}) {
  const [editing, setEditing] = useState(false);
  const { t } = useLanguage();
  const navigate = useNavigate();

  const sides = matchSides(match, userId);
  const mine = sides.isMine;
  const isCompleted = match.status === "completed";
  const isPendingConfirmation = match.status === "pending_confirmation";
  const isDisputed = match.status === "disputed";
  // Round 2 (a correction sent after a dispute) keeps status pending_confirmation
  // and reported_by unchanged — it's the ORIGINAL reporter who now needs to
  // accept/reject the correction, the opposite of round 1's polarity.
  const inCorrectionRound = match.corrected_sets != null;
  const iNeedToConfirm =
    isPendingConfirmation &&
    mine &&
    (inCorrectionRound ? match.reported_by === userId : match.reported_by !== userId);
  const iSentCorrectionPending = isPendingConfirmation && mine && inCorrectionRound && match.corrected_by === userId;
  const correctionAcceptedFinal = isCompleted && mine && inCorrectionRound && match.corrected_by === userId;
  const scheduleState = mine && onStartReport ? matchScheduleState(match, userId) : null;
  const rowStatus = mine && onStartReport ? scheduleRowStatus(match, userId) : null;

  // In my row I'm always on the "start" side, so my row doesn't jump around
  // between rounds; the score/result is shown from that side's perspective.
  // Each side as the row needs it: the name to print, and the one player that
  // name can link to — null in doubles, where a side is two people.
  const sideView = (players, label) => ({
    name: label,
    one: players.length === 1 ? players[0] : null,
  });
  const viewOne = sideView(sides.side1, sides.side1Label);
  const viewTwo = sideView(sides.side2, sides.side2Label);
  const [left, right] = mine && !sides.iAmSide1 ? [viewTwo, viewOne] : [viewOne, viewTwo];
  // The opponent's name can only be a nested <Link> when the row itself
  // renders as a plain <div> — the iNeedToConfirm/completed-mine cases wrap
  // mainRow in a <button>, where a nested link isn't valid.
  const canLinkOpponent = !(iNeedToConfirm || (isCompleted && mine));
  const leftLinkable = !mine && !!left.one;
  const rightLinkable = (mine ? canLinkOpponent : true) && !!right.one;
  const leftIsPlayer1 = left === viewOne;
  const orientLeft = (sets) =>
    sets
      ? leftIsPlayer1
        ? sets
        : sets.map((s) => ({ player1_games: s.player2_games, player2_games: s.player1_games }))
      : null;
  const leftSets = isCompleted ? orientLeft(match.sets) : null;
  // Round 2's SENT tag shows the correction I sent (not yet accepted), so it
  // needs its own oriented copy independent of leftSets (which only reflects
  // match.sets once the match is actually completed).
  const correctedLeftSets = iSentCorrectionPending ? orientLeft(match.corrected_sets) : null;
  // A disputed match keeps both claims side by side, one per original
  // submitter — orient each to "my games first" regardless of who made it.
  const myDisputeSets = isDisputed ? orientLeft(userId === match.reported_by ? match.sets : match.corrected_sets) : null;
  const theirDisputeSets = isDisputed
    ? orientLeft(userId === match.reported_by ? match.corrected_sets : match.sets)
    : null;
  if (editing) {
    return (
      <div className="fx-row is-mine">
        <SetScoreForm
          player1Name={matchSides(match, userId).side1Label}
          player2Name={matchSides(match, userId).side2Label}
          initialSets={match.sets}
          onSubmit={(sets) => {
            onEditScore(sets);
            setEditing(false);
          }}
          onCancel={() => setEditing(false)}
          busy={busy}
          maxSets={maxSets}
          submitLabel="עדכן תוצאה"
        />
      </div>
    );
  }

  const mainRow = (
    <div className="fx-main">
      <span className="fx-name start">
        {leftLinkable ? (
          <Link to={`/players/${left.one.id}`} onClick={(e) => e.stopPropagation()} className="player-name-link">
            <span dir="auto" style={{ unicodeBidi: "isolate" }}>
              {left.name}
            </span>
          </Link>
        ) : (
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {left.name}
          </span>
        )}
      </span>
      <span className="fx-mid">
        {isDisputed ? (
          <span className="fx-sched-tag" dir="ltr">
            {match.void_reason === "not_played" ? t("המשחק לא בוצע") : t("DISPUTED")}
          </span>
        ) : isCompleted ? (
          correctionAcceptedFinal ? (
            <span className="fx-sched-tag bright" dir="ltr">
              {formatSets(leftSets)} · FINAL
            </span>
          ) : (
            <span className="score" dir="ltr">
              {formatSets(leftSets)}
            </span>
          )
        ) : isPendingConfirmation ? (
          iNeedToConfirm ? (
            <span className="state open">{t("לאישור")}</span>
          ) : iSentCorrectionPending ? (
            <span className="fx-sched-tag" dir="ltr">
              {formatSets(correctedLeftSets)} · SENT
            </span>
          ) : (
            <span className="state">{t("ממתין")}</span>
          )
        ) : mine && rowStatus ? (
          <span className={`fx-sched-tag${rowStatus === "asked_you" || rowStatus === "set" ? " bright" : ""}`} dir="ltr">
            {rowStatus === "no_time"
              ? t(FX_STATUS_TAG.no_time)
              : `${formatWeekdayTime(new Date(match.scheduled_at), t)} · ${t(FX_STATUS_TAG[rowStatus])}`}
          </span>
        ) : mine ? (
          <span className="state open">{t("לשחק")}</span>
        ) : (
          <span className="dot" aria-hidden="true" />
        )}
      </span>
      <span className="fx-name end">
        {rightLinkable ? (
          <Link to={`/players/${right.one.id}`} onClick={(e) => e.stopPropagation()} className="player-name-link">
            <span dir="auto" style={{ unicodeBidi: "isolate" }}>
              {right.name}
            </span>
          </Link>
        ) : (
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {right.name}
          </span>
        )}
      </span>
    </div>
  );

  const rowClass = `fx-row${mine ? " is-mine" : ""}`;

  if (iNeedToConfirm) {
    return (
      <button type="button" className={rowClass} onClick={onNeedsConfirm}>
        {mainRow}
      </button>
    );
  }

  if (isCompleted && mine && !correctionAcceptedFinal) {
    return (
      <button type="button" className={rowClass} onClick={() => setEditing(true)}>
        {mainRow}
      </button>
    );
  }

  return (
    <div className={rowClass}>
      {mainRow}
      {mine && iSentCorrectionPending && (
        <div className="fx-actions">
          <span className="fx-secondary">{t("WAITING FOR HIM · THE MATCH DOES NOT COUNT YET")}</span>
        </div>
      )}
      {mine && correctionAcceptedFinal && (
        <div className="fx-actions">
          <span className="fx-secondary">{t("HE ACCEPTED YOUR CORRECTION · TABLE UPDATED")}</span>
        </div>
      )}
      {mine && isDisputed && (
        <div className="fx-dispute-block is-asked">
          {match.void_reason !== "not_played" && (
            <>
              <span className="fx-secondary" dir="ltr">
                YOU {formatSets(myDisputeSets)}
              </span>
              <span className="fx-secondary" dir="ltr">
                HIM {formatSets(theirDisputeSets)}
              </span>
            </>
          )}
          <span className="fx-secondary">{t("NOT COUNTED · NEITHER SIDE GETS THE WIN")}</span>
        </div>
      )}
      {mine && match.status === "pending" && onStartReport && !isReporting && (
        <div className={`fx-actions${rowStatus === "asked_you" ? " is-asked" : ""}`}>
          {rowStatus === "no_time" && (
            <Link to={`/matches/${match.id}`} className="fx-report">
              {t("קבעו זמן")}
              <ChevronIcon aria-hidden="true" />
            </Link>
          )}
          {rowStatus === "sent" && (
            <span className="fx-secondary">
              {t("WAITING FOR HIM")} ·{" "}
              <button type="button" className="fx-cancel-link" onClick={onCancelSchedule} disabled={busy}>
                {t("CANCEL")}
              </button>
            </span>
          )}
          {rowStatus === "asked_you" && (
            <>
              <button type="button" className="fx-report" onClick={onQuickConfirmSchedule} disabled={busy}>
                {t("אשר")}
              </button>
              <button
                type="button"
                className="fx-secondary"
                onClick={() => navigate(`/matches/${match.id}/schedule?step=when`)}
              >
                {t("שנה את הזמן")}
              </button>
            </>
          )}
          {rowStatus === "set" && scheduleState === "ready" && (
            <button type="button" className="fx-report" onClick={onStartReport}>
              <span className="fx-dot" aria-hidden="true" />
              {t("דווח")}
            </button>
          )}
          {rowStatus === "set" && scheduleState === "confirmed_future" && match.court && (
            <span className="fx-secondary">{match.court}</span>
          )}
        </div>
      )}
      {mine && isReporting && scheduleState === "ready" && (
        <SetScoreForm
          player1Name={matchSides(match, userId).side1Label}
          player2Name={matchSides(match, userId).side2Label}
          onSubmit={onSubmitScore}
          onCancel={onCancelForm}
          onCancelMatch={onCancelMatch}
          busy={busy}
          maxSets={maxSets}
        />
      )}
    </div>
  );
}
