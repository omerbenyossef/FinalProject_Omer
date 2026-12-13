import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../AuthContext.jsx";
import { useSport } from "../SportContext.jsx";
import { useLanguage } from "../LanguageContext.jsx";
import Avatar from "../Avatar.jsx";
import { ChevronIcon, PlusIcon, SearchIcon } from "../Icons.jsx";

// What the row has to answer first is *which person is this*. "0 shared
// leagues" is the same sentence for everyone, so when two players share a
// name their rows were indistinguishable — someone searched their own name,
// found a stranger wearing it and invited them thinking it was themselves.
// Level and area differ between people; the record only matters once you
// have actually played them.
function playedSub(p, t, language) {
  const bits = [];
  if (p.level != null) {
    bits.push(
      <span className="mono-num" key="level" dir="ltr">
        {p.provisional ? "~" : ""}
        {p.level.toFixed(1)}
      </span>
    );
  }
  const area = (language === "en" ? p.area_en : p.area) || p.area;
  if (area) bits.push(area);
  if (p.wins > 0 || p.losses > 0) {
    bits.push(
      <span className="mono-num" key="record" dir="ltr">
        {p.wins}W-{p.losses}L
      </span>
    );
  } else if (p.shared_leagues > 0) {
    bits.push(t("{n} ליגות משותפות", { n: p.shared_leagues }));
  }
  if (!bits.length) return t("שחקן חדש");
  return bits.map((bit, i) => (
    <span key={i}>
      {i > 0 && " · "}
      {bit}
    </span>
  ));
}

function isNamesake(p, user) {
  return !!user && !!p.name && p.name.trim() === (user.name || "").trim();
}

export default function FriendlyNew() {
  const { selectedSportId } = useSport();
  const { user } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const presetOpponent = location.state?.presetOpponent ?? null;
  const [query, setQuery] = useState("");
  const [players, setPlayers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [linkBusy, setLinkBusy] = useState(false);
  // The copied link, kept on screen: a silent clipboard write is
  // indistinguishable from a button that does nothing.
  const [copiedLink, setCopiedLink] = useState("");
  const [error, setError] = useState("");
  // Which player's invitation is in flight, so the row can say so.
  const [inviting, setInviting] = useState(null);

  useEffect(() => {
    if (!selectedSportId || presetOpponent) return;
    setLoading(true);
    api
      .searchFriendlyPlayers(selectedSportId, query.trim())
      .then(setPlayers)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [selectedSportId, query, presetOpponent]);

  async function handleInvite(player) {
    // An invitation carries no time any more — "let's play" is the whole of
    // it, and when and where are settled afterwards in the chat. So there is
    // nothing to fill in first: the invitation goes now.
    setError("");
    setInviting(player.id);
    try {
      const match = await api.createFriendlyInvite(player.id, selectedSportId);
      navigate(`/matches/${match.id}`, { replace: true });
    } catch (err) {
      setError(err.message);
      setInviting(null);
    }
  }

  async function handleInviteByLink() {
    setLinkBusy(true);
    setError("");
    setCopiedLink("");
    try {
      const { token } = await api.createFriendlyInviteLink(selectedSportId);
      // Not /signup: the link has to work for a friend who already has an
      // account just as well as for one who doesn't, and it must not offer
      // the sender a way to register again and play themselves.
      const url = `${window.location.origin}/friendly/invite/${token}`;
      // The share sheet is its own confirmation. Without it, a clipboard write
      // says nothing at all, so the link goes on screen either way — and it is
      // the only way out if the clipboard refuses.
      if (navigator.share) {
        try {
          await navigator.share({ url });
        } catch (err) {
          if (err?.name !== "AbortError") setCopiedLink(url);
        }
      } else {
        try {
          await navigator.clipboard?.writeText(url);
        } catch {
          // Blocked clipboard — the link below is still usable.
        }
        setCopiedLink(url);
      }
    } catch (err) {
      setError(err.message || String(err));
    } finally {
      setLinkBusy(false);
    }
  }

  return (
    <div>
      <header className="page-head">
        <Link to="/leagues" className="back-link">
          <ChevronIcon aria-hidden="true" />
          {t("משחק ידידותי חדש")}
        </Link>
        <h1 className="friendly-title">{t("נגד מי אתה משחק?")}</h1>
        <p className="friendly-subtitle">
          {t("משחק ידידותי נספר בדירוג האישי שלך. הוא לא משפיע על טבלאות הליגה.")}
        </p>
      </header>

      {presetOpponent ? (
        <div className="friendly-player-list">
          <div className="friendly-player-row" key={presetOpponent.id}>
            <Avatar name={presetOpponent.name} photoUrl={presetOpponent.photo_url} size={38} />
            <div className="friendly-player-body">
              <div className="friendly-player-name">
                <span dir="auto" style={{ unicodeBidi: "isolate" }}>
                  {presetOpponent.name}
                </span>
              </div>
            </div>
            <button
              type="button"
              className="my-match-report"
              disabled={inviting != null}
              onClick={() => handleInvite(presetOpponent)}
            >
              <span className="my-match-dot" aria-hidden="true" />
              {inviting === presetOpponent.id ? t("שולח…") : t("הזמן")}
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="friendly-search">
            <SearchIcon width={16} height={16} aria-hidden="true" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("חיפוש שחקנים")}
            />
          </div>

          {!query.trim() && (
            <div className="friendly-list-head">
              <span className="friendly-list-label">{t("שיחקתם בעבר")}</span>
            </div>
          )}
          <div className="friendly-player-list">
            {!loading &&
              players.map((p) => (
                <div className="friendly-player-row" key={p.id}>
                  <Avatar name={p.name} photoUrl={p.photo_url} size={38} />
                  <div className="friendly-player-body">
                    <div className="friendly-player-name">
                      <span dir="auto" style={{ unicodeBidi: "isolate" }}>
                        {p.name}
                      </span>
                    </div>
                    <div className="friendly-player-sub" dir="ltr">
                      {playedSub(p, t, language)}
                    </div>
                    {/* You are never in your own search results, so a row
                        carrying your name is somebody else — and it used to
                        look exactly like you. Say so instead of leaving them
                        to find out by inviting a stranger. */}
                    {isNamesake(p, user) && (
                      <div className="friendly-player-warn">{t("שחקן אחר עם השם שלך — לא אתה")}</div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="my-match-report"
                    disabled={inviting != null}
                    onClick={() => handleInvite(p)}
                  >
                    <span className="my-match-dot" aria-hidden="true" />
                    {inviting === p.id ? t("שולח…") : t("הזמן")}
                  </button>
                </div>
              ))}
            {!loading && players.length === 0 && (
              <p className="muted">
                {query.trim() ? t("לא נמצאו שחקנים") : t("עדיין לא שיחקת נגד אף אחד בענף הזה.")}
              </p>
            )}
          </div>
        </>
      )}

      {error && <p className="error">{t(error)}</p>}

      {!presetOpponent && !query.trim() && (
        <>
          <div className="friendly-list-head">
            <span className="friendly-list-label">{t("לא ב-Rally")}</span>
          </div>
          <button
            type="button"
            className="friendly-player-row friendly-link-row"
            onClick={handleInviteByLink}
            disabled={linkBusy}
          >
            <Avatar dim icon={<PlusIcon width={16} height={16} aria-hidden="true" />} size={38} />
            <div className="friendly-player-body">
              <div className="friendly-player-name">{t("הזמנה בקישור")}</div>
              <div className="friendly-player-sub">
                {linkBusy ? t("מכין קישור...") : t("וואטסאפ, או העתקת הקישור")}
              </div>
            </div>
            <ChevronIcon className="chevron-icon" aria-hidden="true" />
          </button>

          {copiedLink && (
            <div className="friendly-copied">
              <p className="friendly-copied-title">{t("הקישור הועתק — אפשר לשלוח אותו")}</p>
              {/* Selectable, and the way out if the clipboard was blocked. */}
              <p className="friendly-copied-url" dir="ltr">
                {copiedLink}
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
