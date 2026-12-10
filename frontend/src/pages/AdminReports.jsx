import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useLanguage } from "../LanguageContext.jsx";
import Avatar from "../Avatar.jsx";
import { ChevronIcon } from "../Icons.jsx";
import { SkeletonBar } from "../Skeleton.jsx";

/* The reports queue, and one player's file.

   Both are one list of people, not a list of reports: four reports about the
   same player are four accounts of one person, and one decision answers all
   of them. */

const RED = ["Abusive or rude", "התנהגות פוגענית"];
const AMBER = ["Faked a score", "Didn't show up", "דיווח תוצאה שקרית", "לא הגיע/ה למשחק"];

function sentenceCase(label) {
  const text = String(label ?? "");
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();
}

function chipTone(reason) {
  if (RED.includes(reason)) return "red";
  if (AMBER.includes(reason)) return "amber";
  return "grey";
}

function ago(iso, t) {
  if (!iso) return "";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return t("לפני {n} דק׳", { n: mins });
  const hours = Math.round(mins / 60);
  if (hours < 24) return t("לפני {n} שע׳", { n: hours });
  return t("לפני {n} ימים", { n: Math.round(hours / 24) });
}

function shortDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getDate()}.${d.getMonth() + 1}`;
}

export function AdminReports() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "resolved" ? "resolved" : "open";
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    api
      .adminReports(tab)
      .then(setData)
      .catch((err) => setError(err.message));
  }, [tab]);

  const rows = data?.rows ?? [];

  return (
    <div className="arp">
      <div className="arp-top">
        <button
          type="button"
          className="arp-back"
          onClick={() => navigate(-1)}
          aria-label={t("חזרה")}
        >
          <ChevronIcon aria-hidden="true" />
        </button>
      </div>

      <h1 className="arp-title">{t("דיווחים")}</h1>
      <p className="arp-sub">
        {data
          ? [
              t("{n} פתוחים", { n: data.open_count }),
              data.oldest_at ? t("הוותיק ביותר {when}", { when: ago(data.oldest_at, t) }) : null,
            ]
              .filter(Boolean)
              .join(" · ")
          : ""}
      </p>

      <div className="arp-tabs" role="tablist">
        {[
          { key: "open", label: t("פתוחים") },
          { key: "resolved", label: t("טופלו") },
        ].map((item) => (
          <button
            type="button"
            key={item.key}
            role="tab"
            aria-selected={tab === item.key}
            className={`arp-tab${tab === item.key ? " is-on" : ""}`}
            onClick={() => setParams({ tab: item.key }, { replace: true })}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error && <p className="error">{t(error)}</p>}
      {data == null && <SkeletonBar />}

      {data && rows.length === 0 && (
        <p className="arp-empty">{tab === "open" ? t("אין דיווחים פתוחים") : t("אין דיווחים שטופלו")}</p>
      )}

      {rows.length > 0 && (
        <div className="arp-list">
          {rows.map((row) => (
            <Link to={`/admin/reports/${row.user.id}`} className="arp-row" key={row.user.id}>
              <Avatar name={row.user.name} photoUrl={row.user.photo_url} size={38} />
              <span className="arp-row-body">
                <span className="arp-row-name">
                  <bdi>{row.user.name}</bdi>
                  {row.reports > 1 && (
                    <span className="arp-count">{t("{n} דיווחים", { n: row.reports })}</span>
                  )}
                </span>
                <span className="arp-row-sub">
                  <span className={`arp-chip arp-chip--${chipTone(row.latest_reason)}`}>
                    {row.latest_reason}
                  </span>
                  {/* The reporter's name is isolated: a line that opens with
                      a Hebrew name flips whole in an English UI, and "by 0 ·
                      רועי min ago" is what that looks like. */}
                  <span className="arp-row-meta">
                    {tab === "open" ? (
                      <>
                        {`${t("ע״י")} `}
                        <bdi>{row.latest_reporter}</bdi>
                        {` · ${ago(row.latest_at, t)}`}
                      </>
                    ) : (
                      `${t(outcomeLabel(row.outcome))} · ${shortDate(row.resolved_at)}`
                    )}
                  </span>
                </span>
              </span>
              <ChevronIcon className="arp-chev" aria-hidden="true" />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

function outcomeLabel(outcome) {
  return (
    {
      dismissed: "נסגר ללא פעולה",
      warned: "אזהרה",
      suspended: "הושעה",
      banned: "נחסם",
    }[outcome] || ""
  );
}

export function AdminReportDetail() {
  const { playerId } = useParams();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Suspend and ban are asked twice.
  const [confirming, setConfirming] = useState(null);

  const load = useCallback(() => {
    api
      .adminReportDetail(playerId)
      .then(setData)
      .catch((err) => setError(err.message));
  }, [playerId]);

  useEffect(load, [load]);

  async function act(action) {
    setBusy(true);
    setError("");
    try {
      await api.adminReportAction(playerId, action, note.trim() || null);
      navigate("/admin/reports");
    } catch (err) {
      setError(err.message);
      setBusy(false);
      setConfirming(null);
    }
  }

  async function removeScore(reportId) {
    setBusy(true);
    try {
      await api.adminRemoveScore(reportId);
      load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (!data) {
    return (
      <div className="arp">
        {error ? <p className="error">{t(error)}</p> : <SkeletonBar />}
      </div>
    );
  }

  const joined = data.joined_at ? new Date(data.joined_at) : null;

  return (
    <div className="arp">
      <div className="arp-top">
        <button
          type="button"
          className="arp-back"
          onClick={() => navigate(-1)}
          aria-label={t("חזרה")}
        >
          <ChevronIcon aria-hidden="true" />
        </button>
      </div>

      <header className="arp-head">
        <Avatar name={data.user.name} photoUrl={data.user.photo_url} size={52} />
        <div className="arp-head-body">
          <h1 className="arp-head-name">
            <bdi>{data.user.name}</bdi>
          </h1>
          <span className="arp-head-sub">
            {[
              data.open_reports === 1
                ? t("דיווח אחד")
                : t("{n} דיווחים", { n: data.open_reports }),
              data.reporters === 1 ? t("אדם אחד") : t("{n} אנשים", { n: data.reporters }),
              joined ? t("הצטרף {date}", { date: shortDate(data.joined_at) }) : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </div>
        <Link to={`/players/${data.user.id}`} className="arp-profile">
          {t("פרופיל")}
        </Link>
      </header>

      {error && <p className="error">{t(error)}</p>}

      {data.current.map((item) => (
        <div className="arp-card" key={item.id}>
          <div className="arp-card-head">
            <span className={`arp-chip arp-chip--${chipTone(item.reason)}`}>{item.reason}</span>
            <span className="arp-row-meta">{ago(item.created_at, t)}</span>
          </div>
          {item.details && <p className="arp-quote">“{item.details}”</p>}
          <p className="arp-card-meta">
            {`${t("ע״י")} `}
            <bdi>{item.reporter_name}</bdi>
            {item.league_name && (
              <>
                {" · "}
                <bdi>{item.league_name}</bdi>
                {item.round_number ? ` · ${sentenceCase(t("מחזור {n}", { n: item.round_number }))}` : ""}
              </>
            )}
          </p>
          {item.match_score && (
            <div className="arp-score">
              <span dir="ltr">
                {t("תוצאה")}: {item.match_score}
                {item.match_reported_by ? ` · ${t("דווח ע״י")} ${item.match_reported_by}` : ""}
              </span>
              <button
                type="button"
                className="arp-remove"
                disabled={busy}
                onClick={() => removeScore(item.id)}
              >
                {t("מחיקת התוצאה")}
              </button>
            </div>
          )}
        </div>
      ))}

      {data.earlier.length > 0 && (
        <>
          <h2 className="arp-section">{t("דיווחים קודמים")}</h2>
          <div className="arp-earlier">
            {data.earlier.map((item) => (
              <div className="arp-earlier-row" key={item.id}>
                <span className={`arp-chip arp-chip--${chipTone(item.reason)}`}>{item.reason}</span>
                <span className="arp-row-meta">
                  {`${t("ע״י")} `}
                  <bdi>{item.reporter_name}</bdi>
                  {` · ${shortDate(item.created_at)} · ${t(outcomeLabel(item.status))}`}
                </span>
              </div>
            ))}
          </div>
        </>
      )}

      <textarea
        className="arp-note"
        value={note}
        maxLength={500}
        onChange={(e) => setNote(e.target.value)}
        placeholder={t("הערה לשחקן (לא חובה)")}
      />

      <div className="arp-actions">
        <button type="button" className="arp-btn" disabled={busy} onClick={() => act("dismiss")}>
          {t("סגירה ללא פעולה")}
        </button>
        <button
          type="button"
          className="arp-btn arp-btn--warn"
          disabled={busy}
          onClick={() => act("warn")}
        >
          {t("מתן אזהרה")}
        </button>
        <button
          type="button"
          className="arp-btn arp-btn--suspend"
          disabled={busy}
          onClick={() => setConfirming("suspend")}
        >
          {t("השעיה ל-7 ימים")}
        </button>
        <button
          type="button"
          className="arp-btn arp-btn--ban"
          disabled={busy}
          onClick={() => setConfirming("ban")}
        >
          {t("חסימת החשבון")}
        </button>
      </div>

      {confirming && (
        <div className="sf-overlay sf-overlay--center" onClick={() => setConfirming(null)}>
          <div className="sf-dialog" onClick={(e) => e.stopPropagation()}>
            <h2 className="sf-dialog-title">
              {confirming === "ban" ? t("לחסום את") : t("להשעות את")} <bdi>{data.user.name}</bdi>?
            </h2>
            <p className="sf-dialog-text">
              {confirming === "ban"
                ? t("החשבון יינעל, והשחקן יוסר מהליגות שלו. התוצאות שלו יישארו בהיסטוריה.")
                : t("השחקן לא יוכל להזמין, להצטרף או לדווח תוצאות במשך שבוע.")}
            </p>
            <button
              type="button"
              className="sf-dialog-danger"
              disabled={busy}
              onClick={() => act(confirming)}
            >
              {confirming === "ban" ? t("חסימת החשבון") : t("השעיה")}
            </button>
            <button type="button" className="sf-dialog-cancel" onClick={() => setConfirming(null)}>
              {t("ביטול")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
