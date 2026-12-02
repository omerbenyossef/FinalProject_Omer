import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useSport } from "../SportContext.jsx";
import { usePairs } from "../PairContext.jsx";
import { useLanguage } from "../LanguageContext.jsx";
import { useLiveData } from "../liveData.js";
import Avatar from "../Avatar.jsx";
import { tintColor, tintFor } from "../tint.js";
import { ChevronIcon, PlusIcon } from "../Icons.jsx";
import { SkeletonBar } from "../Skeleton.jsx";
import {
  dayMonthPadded as dayMonth,
  weekdayName,
} from "../matchUtils.js";
import JoinGames from "./JoinGames.jsx";
import Leagues from "./Leagues.jsx";

/* 205a — Play.

   It replaces the three-tile hub (189b), which answered "what kinds of game
   exist" — a question nobody arrived with. The two screens are now split by
   what the reader came to do: Home is what is happening, and this is where
   something gets done. Leagues and open games stop being pushed pages behind
   a tile and become tabs; a friendly, which is one tap and no list, becomes
   the button floating over all three.

   The first tab is the one the hub never had: every match of mine, grouped
   by when — which is how somebody looking for a match thinks of it, and was
   the thing people could not find. */

const TAB_KEY = "rally-play-tab";
const TABS = ["matches", "open", "leagues"];

function startOfDay(date) {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  return d;
}

function hhmm(date) {
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

export default function Play() {
  const { selectedSportId } = useSport();
  const { selectedPair, pairLensReady } = usePairs();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();

  const [matches, setMatches] = useState(null);
  const [gameCount, setGameCount] = useState(null);
  const [myGames, setMyGames] = useState([]);
  const [leagueCount, setLeagueCount] = useState(null);

  // The tab the reader last chose, because this screen is somewhere they come
  // back to. A link from Home names its own tab and wins over the memory.
  const [tab, setTab] = useState(() => {
    const asked = params.get("tab");
    if (TABS.includes(asked)) return asked;
    const remembered = localStorage.getItem(TAB_KEY);
    return TABS.includes(remembered) ? remembered : "matches";
  });

  function choose(next) {
    setTab(next);
    try {
      localStorage.setItem(TAB_KEY, next);
    } catch {
      // A browser that refuses storage still gets a working screen.
    }
    // The tab is in the URL so going back lands where it was left, and so a
    // link into one tab can be shared.
    const copy = new URLSearchParams(params);
    copy.set("tab", next);
    setParams(copy, { replace: true });
  }

  const load = useCallback(() => {
    if (!selectedSportId || !pairLensReady) return;
    api
      .myMatches(selectedSportId, selectedPair?.id)
      .then(setMatches)
      .catch(() => setMatches([]));
    api
      .openGames(selectedSportId)
      .then((games) => {
        setGameCount(games.filter((g) => !g.mine && !g.joined && !g.blocked_reason).length);
        // A game I opened or took a seat in is a fixture of mine: a time, a
        // place, and people turning up. It is not on the join page any more
        // — that page is other people's games — so this is where it lives.
        // Once it fills it becomes a real match and leaves again.
        setMyGames(games.filter((g) => (g.mine || g.joined) && !g.match_id));
      })
      .catch(() => {
        setGameCount(0);
        setMyGames([]);
      });
    api
      .myLeagues(selectedPair?.id)
      .then((leagues) => setLeagueCount(leagues.filter((l) => l.sport?.id === selectedSportId).length))
      .catch(() => setLeagueCount(0));
  }, [selectedSportId, selectedPair?.id, pairLensReady]);

  useEffect(load, [load]);
  // Somebody else reporting a result is this screen's business too.
  useLiveData(load);

  // How many days away a date is, which can be negative. calendarDaysUntil
  // clamps at zero — it is written for countdowns — and a match from August
  // came back as "0 days away", which is how three closed rounds all ended up
  // under a heading that said "Today".
  const todayKey = startOfDay(new Date()).getTime();
  const dayOffset = (date) => Math.round((startOfDay(date).getTime() - todayKey) / 86400000);

  const rows = matches ?? [];
  // This list answers one question: what do I still have to go and play.
  //
  // So a match that has been played is not in it, whoever the score is
  // waiting on, and neither is one both sides agreed never happened. Those
  // are paperwork, not fixtures — they have their own screen, and the line
  // at the foot of the list leads to it rather than mixing them in here.
  const done = (m) =>
    m.state === "not_played" ||
    m.state === "played" ||
    m.state === "confirm_mine" ||
    m.state === "waiting_on_them";
  // A league match whose round has already closed is not a fixture either,
  // whatever state it is in. Three of them sat under "not scheduled" saying
  // "ends SAT" about a Saturday in September — offering to arrange a match
  // in a round that is over. The app already has a screen for leftover
  // business, and that is where they belong.
  const leftover = (m) =>
    !done(m) && m.round_ends_at && new Date(m.round_ends_at).getTime() < Date.now();
  const stale = rows.filter(leftover);
  const toPlay = rows.filter((m) => !done(m) && !leftover(m));
  // A proposed time that has already gone by is void — the server will not
  // confirm it — so the match has no date any more and belongs with the
  // others that need one, not under a day heading in the past.
  const scheduled = toPlay.filter(
    (m) => m.scheduled_at && new Date(m.scheduled_at).getTime() >= Date.now()
  );
  // A match in a round nobody has reached yet is not "waiting for a time" —
  // there is nothing to arrange until the round opens. Two of them sat under
  // "not scheduled" next to a live one, all three saying "ends SAT", because
  // every round in a league ends on a Saturday.
  const notYet = (m) =>
    m.round_starts_at && new Date(m.round_starts_at).getTime() > Date.now();
  const rest2 = toPlay.filter((m) => !scheduled.includes(m));
  const later = rest2.filter(notYet);
  const undated = rest2.filter((m) => !notYet(m));

  // The sub-line under the title: the first of these that is true, so the
  // screen opens by naming the thing that is actually owed.
  const subline = (() => {
    if (matches == null) return "";
    if (undated.length)
      return undated.length === 1
        ? t("משחק אחד מחכה לתיאום")
        : t("{n} משחקים מחכים לתיאום", { n: undated.length });
    const next = scheduled[0];
    if (next) {
      const at = new Date(next.scheduled_at);
      return t("הבא: {day} {time} מול {name}", {
        day:
          dayOffset(at) === 0
            ? t("היום")
            : dayOffset(at) === 1
              ? t("מחר")
              : weekdayName(at, t),
        time: hhmm(at),
        name: next.opponent_name,
      });
    }
    // It used to end "join a game below", which it said whether or not there
    // was a single game to join — and the tab beside it was reading 0.
    return t("עוד לא נקבע כלום");
  })();

  // Scheduled matches, in day-sized groups: today, tomorrow, then each day by
  // its own name. A list of twelve rows with dates in them is a spreadsheet;
  // the day is the heading people actually scan for.
  const dayGroups = (() => {
    const byDay = new Map();
    const put = (at, item) => {
      const key = startOfDay(at).getTime();
      if (!byDay.has(key)) byDay.set(key, []);
      byDay.get(key).push(item);
    };
    for (const match of scheduled) put(new Date(match.scheduled_at), { kind: "match", match });
    // An open game of mine sits in the same day as a league match, because
    // on the day itself they are the same thing: somewhere to be, with a
    // racket.
    for (const game of myGames) {
      const at = new Date(game.starts_at);
      if (at.getTime() >= Date.now()) put(at, { kind: "game", game });
    }
    for (const items of byDay.values())
      items.sort(
        (a, b) =>
          new Date(a.match?.scheduled_at ?? a.game.starts_at) -
          new Date(b.match?.scheduled_at ?? b.game.starts_at)
      );
    return [...byDay.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([key, items]) => {
        const day = new Date(key);
        const away = dayOffset(day);
        return {
          key: `d${key}`,
          title: away === 0 ? t("היום") : away === 1 ? t("מחר") : weekdayName(day, t),
          // The weekday alone is ambiguous past this week — "Sunday" could be
          // in four days or in eleven — so the date rides along beside it.
          sub: away <= 1 ? `${weekdayName(day, t)} ${dayMonth(day)}` : dayMonth(day),
          items,
        };
      });
  })();

  function contextLine(match) {
    // Only a match with a time still ahead of it prints a time. One whose
    // proposed time has gone by is sitting under "not scheduled", and
    // printing the dead date there would contradict the heading above it —
    // so it says what it is waiting on instead: the round, and when it
    // closes.
    if (scheduled.includes(match)) {
      const at = new Date(match.scheduled_at);
      return [hhmm(at), match.place].filter(Boolean).join(" · ");
    }
    const parts = [];
    if (match.round) parts.push(t("מחזור {n}", { n: match.round }));
    // With the date, not just the weekday: rounds are whole weeks, so every
    // one of them ends on a Saturday and "ends Sat" told the reader nothing
    // about which round they were looking at.
    if (notYet(match))
      parts.push(t("נפתח {date}", { date: dayMonth(new Date(match.round_starts_at)) }));
    else if (match.round_ends_at)
      parts.push(
        t("נסגר {day} {date}", {
          day: weekdayName(new Date(match.round_ends_at), t),
          date: dayMonth(new Date(match.round_ends_at)),
        })
      );
    if (!parts.length) parts.push(match.league_name || t("ידידותי"));
    return parts.join(" · ");
  }

  function side(match) {
    if (match.state === "played")
      return { kind: "go", label: t("דווח תוצאה"), to: `/matches/${match.id}` };
    if (match.state === "confirm_mine")
      return { kind: "go", label: t("אשר תוצאה"), to: `/matches/${match.id}/confirm` };
    // A proposed time that has already gone by cannot be confirmed — the
    // server refuses a past time — so the row must not keep offering it.
    // What is left to do is agree a new one.
    const stale =
      (match.state === "time_from_them" || match.state === "time_from_me") &&
      match.scheduled_at &&
      new Date(match.scheduled_at).getTime() < Date.now();
    if (stale) return { kind: "outline", label: t("קבעו זמן"), to: `/matches/${match.id}` };
    if (match.state === "time_from_them")
      return { kind: "go", label: t("אשר את השעה"), to: `/matches/${match.id}` };
    if (match.state === "no_time")
      return { kind: "outline", label: t("קבעו זמן"), to: `/matches/${match.id}` };
    if (match.state === "not_played")
      return { kind: "outline", label: t("תיאום במחזור אחר"), to: `/matches/${match.id}/reschedule` };
    if (match.state === "waiting_on_them" || match.state === "time_from_me")
      return { kind: "quiet", label: t("מחכה ל{name}", { name: match.opponent_name }) };
    return { kind: "ok", label: t("מאושר") };
  }

  function matchRow(match) {
    const action = side(match);
    return (
      <button
        type="button"
        className="pl-row"
        key={`m${match.id}`}
        onClick={() => navigate(`/matches/${match.id}`)}
        style={{ "--tint": tintFor(match.opponent_name) }}
      >
        <Avatar
          name={match.opponent_name}
          photoUrl={match.opponent_photo_url}
          size={40}
          background={tintColor(match.opponent_name)}
          color="#0e1116"
          fontFamily="var(--display)"
          fontSize={18}
        />
        <span className="pl-row-text">
          <span className="pl-row-name">
            {`${t("מול")} `}
            <bdi>{match.opponent_name}</bdi>
          </span>
          <span className="pl-row-ctx" dir="auto">
            {contextLine(match)}
          </span>
        </span>
        {action.kind === "go" || action.kind === "outline" ? (
          <span
            className={action.kind === "go" ? "pl-go" : "pl-outline"}
            onClick={(e) => {
              e.stopPropagation();
              navigate(action.to);
            }}
          >
            {action.label}
          </span>
        ) : (
          <span className={`pl-chip${action.kind === "ok" ? " is-ok" : ""}`}>
            {action.kind === "ok" && (
              <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <polyline
                  points="5 12.5 10 17.5 19 7"
                  stroke="currentColor"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            )}
            {action.label}
          </span>
        )}
      </button>
    );
  }

  // A game of mine that has not filled yet. It is deliberately not a match
  // row: there is no opponent to name, and the thing it is waiting for is
  // somebody taking the seat, not a time or a score.
  function gameRow(game) {
    const at = new Date(game.starts_at);
    const left = game.seats_left;
    return (
      <button
        type="button"
        className="pl-row pl-row--game"
        key={`g${game.id}`}
        onClick={() => navigate("/games/open")}
      >
        <span className="pl-game-mark" aria-hidden="true">
          +
        </span>
        <span className="pl-row-text">
          <span className="pl-row-name" dir="auto">
            {game.where
              ? t("{format} ב{venue}", {
                  format: game.is_doubles ? t("זוגות") : t("יחידים"),
                  venue: game.where,
                })
              : game.is_doubles
                ? t("זוגות")
                : t("יחידים")}
          </span>
          <span className="pl-row-ctx" dir="auto">
            {[hhmm(at), game.mine ? t("האירוע שלך") : t("הצטרפת")].filter(Boolean).join(" · ")}
          </span>
        </span>
        <span className="pl-chip">
          {left === 1 ? t("נותר מקום אחד") : t("נותרו {n} מקומות", { n: left })}
        </span>
      </button>
    );
  }

  function group(title, sub, items, key) {
    items = items.map((i) => (i.kind ? i : { kind: "match", match: i }));
    if (!items.length) return null;
    return (
      <section className="pl-group" key={key}>
        <div className="pl-group-head">
          <h2 className="pl-group-title">{title}</h2>
          {sub && (
            <span className="pl-group-sub" dir="ltr">
              {sub}
            </span>
          )}
        </div>
        <div className="pl-card">
          {items.map((item) =>
            item.kind === "game" ? gameRow(item.game) : matchRow(item.match)
          )}
        </div>
      </section>
    );
  }

  const tabs = [
    { key: "matches", label: t("המשחקים שלי"), count: matches == null ? null : toPlay.length + myGames.length },
    { key: "open", label: t("להצטרף"), count: gameCount },
    { key: "leagues", label: t("ליגות"), count: leagueCount },
  ];

  return (
    <div className="pl">
      <div className="pl-tabs" role="tablist">
        {tabs.map((item) => (
          <button
            type="button"
            key={item.key}
            role="tab"
            aria-selected={tab === item.key}
            className={`pl-tab${tab === item.key ? " is-on" : ""}`}
            onClick={() => choose(item.key)}
          >
            <span className="pl-tab-label">{item.label}</span>
            <span className="pl-tab-count" dir="ltr">
              {item.count == null ? "" : item.count}
            </span>
          </button>
        ))}
      </div>

      {tab === "matches" && (
        <div className="pl-matches">
          <header className="pl-head">
            <h1 className="pl-title">{t("המשחקים שלי")}</h1>
            <p className="pl-sub" dir="auto">
              {subline}
            </p>
          </header>
          {matches == null ? (
            <SkeletonBar />
          ) : toPlay.length === 0 ? (
            <div className="pl-empty">
              <p className="pl-empty-text">{t("אין לך משחקים לשחק")}</p>
              {/* Only offer the other tab when it has something in it. The
                  button was here unconditionally, so a player with nothing to
                  join was sent to an empty screen to find it. */}
              {gameCount > 0 ? (
                <Link to="/games?tab=open" className="btn-secondary btn-small">
                  {gameCount === 1
                    ? t("אירוע אחד לידך")
                    : t("{n} אירועים לידך", { n: gameCount })}
                </Link>
              ) : (
                <p className="pl-empty-sub">{t("אין כרגע אירועים לידך")}</p>
              )}
            </div>
          ) : (
            <>
              {dayGroups.map((g) => group(g.title, g.sub, g.items, g.key))}
              {group(t("בלי תאריך"), null, undated, "undated")}
              {group(t("מחזורים הבאים"), null, later, "later")}
            </>
          )}

          {/* The "waiting on a score" line used to sit here too. It counted
              four different states — played, awaiting my confirmation,
              awaiting theirs, and agreed not played — under one sentence that
              claimed all of them wanted a score from this player, and most of
              them didn't. The home screen names the one that is actually next
              and leads to it; this list is for matches still to play. */}
          {stale.length > 0 && (
            <Link to="/needs-you" className="pl-owed">
              {stale.length === 1
                ? t("משחק אחד מהעבר בלי תוצאה")
                : t("{n} משחקים מהעבר בלי תוצאה", { n: stale.length })}
              <ChevronIcon aria-hidden="true" />
            </Link>
          )}
        </div>
      )}

      {/* The two lists are the screens that already existed, with their own
          top bars off: here they are tabs, not pages somebody pushed. */}
      {tab === "open" && <JoinGames />}
      {tab === "leagues" && <Leagues embedded />}

      {/* A friendly is one tap and no list, so it is not a tab — it is the
          button over all three of them. */}
      {/* The button over the tabs does what the tab in front of it is about.
          On "join" that is opening an event of your own — which had no way in
          at all once this screen replaced the old open-games page. */}
      {tab === "open" ? (
        <button type="button" className="pl-fab" onClick={() => navigate("/games/open/new")}>
          <PlusIcon aria-hidden="true" />
          {t("פתיחת אירוע")}
        </button>
      ) : (
        <button type="button" className="pl-fab" onClick={() => navigate("/friendly/new")}>
          <PlusIcon aria-hidden="true" />
          {t("משחק ידידותי")}
        </button>
      )}
    </div>
  );
}
