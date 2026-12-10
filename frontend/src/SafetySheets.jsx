import { useState } from "react";
import { api } from "./api";
import { useLanguage } from "./LanguageContext.jsx";
import { FlagIcon, BlockIcon } from "./Icons.jsx";

/* Report and block.

   Neither belongs on the page itself: they are rare, they are serious, and a
   red button beside "Invite to a friendly" would make every profile read as a
   warning. They live behind the ⋯ in the corner, where people already look
   for them. */

const REASONS = [
  { key: "no_show", label: "לא הגיע/ה למשחק" },
  { key: "abusive", label: "התנהגות פוגענית" },
  { key: "fake_score", label: "דיווח תוצאה שקרית" },
  { key: "fake_profile", label: "פרופיל מזויף" },
  { key: "other", label: "משהו אחר" },
];

function firstName(name) {
  return String(name || "").trim().split(/\s+/)[0] || "";
}

function Sheet({ children, onClose }) {
  return (
    <div className="sf-overlay" onClick={onClose}>
      <div className="sf-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sf-handle" aria-hidden="true" />
        {children}
      </div>
    </div>
  );
}

function Name({ children }) {
  return (
    <span dir="auto" style={{ unicodeBidi: "isolate" }}>
      {children}
    </span>
  );
}

/** The ⋯ menu: what can be done about this player. */
export function SafetyMenu({ player, iBlocked, onClose, onReport, onBlock, onUnblock }) {
  const { t } = useLanguage();
  const first = firstName(player.name);
  return (
    <Sheet onClose={onClose}>
      <div className="sf-rows">
        <button type="button" className="sf-row" onClick={onReport}>
          <span className="sf-row-icon" aria-hidden="true">
            <FlagIcon />
          </span>
          <span className="sf-row-body">
            <span className="sf-row-title">
              {t("דיווח על")} <Name>{first}</Name>
            </span>
            <span className="sf-row-sub">{t("ספרו לנו מה קרה. הוא לא יידע שזה אתם.")}</span>
          </span>
        </button>

        {iBlocked ? (
          <button type="button" className="sf-row" onClick={onUnblock}>
            <span className="sf-row-icon" aria-hidden="true">
              <BlockIcon />
            </span>
            <span className="sf-row-body">
              <span className="sf-row-title">
                {t("ביטול חסימה של")} <Name>{first}</Name>
              </span>
              <span className="sf-row-sub">{t("תחזרו לראות אחד את השני באפליקציה.")}</span>
            </span>
          </button>
        ) : (
          <button type="button" className="sf-row" onClick={onBlock}>
            <span className="sf-row-icon sf-row-icon--red" aria-hidden="true">
              <BlockIcon />
            </span>
            <span className="sf-row-body">
              <span className="sf-row-title sf-row-title--red">
                {t("חסימת")} <Name>{first}</Name>
              </span>
              <span className="sf-row-sub">{t("לא תראו אחד את השני ולא תקבלו הזמנות.")}</span>
            </span>
          </button>
        )}
      </div>

      <button type="button" className="sf-cancel" onClick={onClose}>
        {t("ביטול")}
      </button>
    </Sheet>
  );
}

/** Choose one reason, add what happened, send. */
export function ReportSheet({ player, matchId, onClose, onSent }) {
  const { t } = useLanguage();
  const [reason, setReason] = useState(null);
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = firstName(player.name);
  // "Something else" says nothing on its own, so for that one the box is the
  // report.
  const ready = !!reason && (reason !== "other" || details.trim().length > 0);

  async function send() {
    setBusy(true);
    setError("");
    try {
      await api.reportPlayer({
        reported_id: player.id,
        reason,
        details: details.trim() || null,
        match_id: matchId ?? null,
      });
      onSent();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2 className="sf-title">
        {t("דיווח על")} <Name>{first}</Name>
      </h2>
      <p className="sf-sub">{t("על מה אתם מדווחים?")}</p>

      <div className="sf-reasons">
        {REASONS.map((item) => (
          <button
            type="button"
            key={item.key}
            className={`sf-reason${reason === item.key ? " on" : ""}`}
            onClick={() => setReason(item.key)}
          >
            <span>{t(item.label)}</span>
            <span className="sf-radio" aria-hidden="true" />
          </button>
        ))}
      </div>

      <textarea
        className="sf-details"
        value={details}
        maxLength={500}
        onChange={(e) => setDetails(e.target.value)}
        placeholder={reason === "other" ? t("מה קרה?") : t("פרטים (לא חובה)")}
      />

      {error && <p className="error">{t(error)}</p>}

      <button type="button" className="sf-send" disabled={!ready || busy} onClick={send}>
        {busy ? t("שולח...") : t("שליחת דיווח")}
      </button>
    </Sheet>
  );
}

/** Blocking is the one thing here that changes what both of them see, so it
    is asked twice. */
export function BlockConfirm({ player, onClose, onBlocked }) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = firstName(player.name);

  async function block() {
    setBusy(true);
    setError("");
    try {
      await api.blockPlayer(player.id);
      onBlocked();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="sf-overlay sf-overlay--center" onClick={onClose}>
      <div className="sf-dialog" onClick={(e) => e.stopPropagation()}>
        <span className="sf-dialog-icon" aria-hidden="true">
          <BlockIcon />
        </span>
        <h2 className="sf-dialog-title">
          {t("לחסום את")} <Name>{first}</Name>?
        </h2>
        <p className="sf-dialog-text">
          {t("הוא לא יוכל להזמין אתכם או לראות את הפרופיל שלכם. משחקי ליגה שכבר קיימים יישארו.")}
        </p>
        {error && <p className="error">{t(error)}</p>}
        <button type="button" className="sf-dialog-danger" disabled={busy} onClick={block}>
          {busy ? t("חוסם...") : t("חסימה")}
        </button>
        <button type="button" className="sf-dialog-cancel" onClick={onClose}>
          {t("ביטול")}
        </button>
      </div>
    </div>
  );
}

/** One line, gone in a few seconds. Used for "report sent" and "X is
    blocked" — both are confirmations, not decisions. */
export function Toast({ text }) {
  return <div className="sf-toast">{text}</div>;
}
