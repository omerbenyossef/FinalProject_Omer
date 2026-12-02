import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../AuthContext.jsx";
import { useLanguage } from "../LanguageContext.jsx";
import { useOpenAction } from "../OpenActionContext.jsx";
import { ChevronIcon } from "../Icons.jsx";
import EmptyLine from "../EmptyLine.jsx";
import { acceptFriendlyInvitation, formatWeekdayDateTime, timeAgoLabel } from "../matchUtils.js";

// Friendly invitations waiting for an answer. They are deliberately kept out
// of the week's carousel — nothing is scheduled until one is accepted.
export default function Invites() {
  const { t } = useLanguage();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { nextMatches, matchesLoading, reload } = useOpenAction();
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  // League invitations with a name on them, sent from inside the app. They
  // belong on this screen for the same reason the friendlies do: somebody is
  // waiting on an answer.
  const [leagueInvites, setLeagueInvites] = useState([]);

  const loadLeagueInvites = useCallback(() => {
    api
      .myLeagueInvitations()
      .then(setLeagueInvites)
      .catch(() => setLeagueInvites([]));
  }, []);

  useEffect(loadLeagueInvites, [loadLeagueInvites]);

  async function answerLeague(invite, accept) {
    setBusyId(`lg${invite.id}`);
    setError("");
    try {
      if (!accept) {
        await api.declineLeagueInvitation(invite.id);
      } else if (invite.is_doubles) {
        // A doubles league is entered by a pair, and which pair is a question
        // this row cannot ask. The league's own screen asks it.
        navigate(`/leagues/${invite.league_id}`);
        return;
      } else {
        await api.acceptLeagueInvitation(invite.id);
        navigate(`/leagues/${invite.league_id}`);
        return;
      }
      loadLeagueInvites();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  }

  const invites = nextMatches.filter(
    (entry) =>
      entry.kind === "friendly" &&
      entry.match.invite_status === "pending" &&
      // Invitations sent TO me rather than BY me: whoever opened the friendly
      // is its player1. Safe to read the column directly — a friendly is
      // always between two people, so it never has the pairs that make
      // player1/player2 only half the story.
      entry.match.player1.id !== user?.id
  );

  async function run(matchId, fn, { thenChat = false } = {}) {
    setBusyId(matchId);
    setError("");
    try {
      await fn();
      await reload();
      // Accepting settles that you are playing; it settles nothing about
      // when. The conversation is where that gets sorted, so that is where
      // accepting lands.
      if (thenChat) {
        navigate(`/matches/${matchId}/chat`);
        return;
      }
    } catch (err) {
      // 409 means several times were offered and one has to be picked — that
      // choice lives on the match's own screen.
      if (err.status === 409) {
        navigate(`/matches/${matchId}`);
        return;
      }
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="sched-page needs-page">
      <div className="sched-nav">
        <button type="button" className="sched-nav-back" onClick={() => navigate(-1)} aria-label={t("חזרה")}>
          <ChevronIcon aria-hidden="true" />
        </button>
        <span className="sched-nav-label">{t("INVITES")}</span>
      </div>

      <div className="needs-count">{invites.length + leagueInvites.length}</div>
      <div className="needs-count-sub">{t("מחכה לתשובה שלך")}</div>

      {error && <p className="error">{t(error)}</p>}

      {leagueInvites.length > 0 && (
        <div className="needs-list">
          {leagueInvites.map((invite) => {
            const busy = busyId === `lg${invite.id}`;
            return (
              <div className="needs-item" key={`lg${invite.id}`}>
                <div className="needs-item-head">
                  <span className="needs-item-type">{t("הזמנה לליגה")}</span>
                  {invite.created_at && (
                    <span className="needs-item-age" dir="ltr">
                      {timeAgoLabel(new Date(invite.created_at), t)}
                    </span>
                  )}
                </div>
                <div className="needs-item-opponent">
                  <span className="needs-item-name" dir="auto">
                    {invite.league_name}
                  </span>
                </div>
                {/* The name is isolated: a line that opens with a Hebrew name
                    flips whole in an English UI. */}
                <div className="needs-item-context" dir="ltr">
                  <bdi>{invite.inviter_name}</bdi> {t("הזמין/ה אותך")}
                  {` · ${t("{n} שחקנים", { n: invite.members })}`}
                </div>
                <div className="needs-item-actions">
                  <button
                    type="button"
                    className="needs-action-primary lime"
                    disabled={busy}
                    onClick={() => answerLeague(invite, true)}
                  >
                    <span className="needs-action-dot" aria-hidden="true" />
                    {invite.is_doubles ? t("לליגה") : t("הצטרפות לליגה")}
                  </button>
                  <button
                    type="button"
                    className="needs-action-secondary"
                    disabled={busy}
                    onClick={() => answerLeague(invite, false)}
                  >
                    {t("דחה הזמנה")}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {!matchesLoading && invites.length === 0 && leagueInvites.length === 0 && (
        <EmptyLine sentence={t("אין הזמנות שמחכות לתשובה שלך.")} />
      )}

      <div className="needs-list">
        {invites.map((entry) => {
          const m = entry.match;
          const inviter = m.player1;
          const busy = busyId === m.id;
          return (
            <div className="needs-item" key={m.id}>
              <div className="needs-item-head">
                <span className="needs-item-type">{t("FRIENDLY INVITE")}</span>
                <span className="needs-item-age" dir="ltr">
                  {timeAgoLabel(new Date(m.created_at), t)}
                </span>
              </div>
              <div className="needs-item-opponent">
                <Link to={`/players/${inviter.id}`} className="needs-item-name">
                  <span dir="auto" style={{ unicodeBidi: "isolate" }}>
                    {inviter.name}
                  </span>
                </Link>
              </div>
              <div className="needs-item-context" dir="auto">
                {m.scheduled_at
                  ? formatWeekdayDateTime(new Date(m.scheduled_at), t)
                  : t("הזמין/ה אותך למשחק ידידותי")}
              </div>
              <div className="needs-item-actions">
                <button
                  type="button"
                  className="needs-action-primary lime"
                  disabled={busy}
                  onClick={() =>
                    run(m.id, () => acceptFriendlyInvitation(api, m), {
                      // With a time already proposed, accepting agrees to it
                      // and there is nothing left to arrange.
                      thenChat: !m.scheduled_at,
                    })
                  }
                >
                  <span className="needs-action-dot" aria-hidden="true" />
                  {t("אשר הזמנה")}
                </button>
                <button
                  type="button"
                  className="needs-action-secondary"
                  disabled={busy}
                  onClick={() => run(m.id, () => api.declineFriendlyInvite(m.id))}
                >
                  {t("דחה הזמנה")}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
