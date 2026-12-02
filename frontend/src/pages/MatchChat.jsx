import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useLanguage } from "../LanguageContext.jsx";
import Avatar from "../Avatar.jsx";
import { ChevronIcon } from "../Icons.jsx";
import { SkeletonBar } from "../Skeleton.jsx";
import { detailOpponent } from "../matchUtils.js";

/* The players' conversation about one match — two of them in singles, four in
   doubles, where it is a group chat and every line has to say who wrote it.
   No websockets in this stack,
   so it polls while the screen is open and stops the moment it isn't — a tab
   left open in a pocket shouldn't keep asking. */

const POLL_MS = 6000;

function hhmm(date) {
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

function dayKey(date) {
  return date.toDateString();
}

function dayLabel(date, t) {
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86400000);
  if (dayKey(date) === dayKey(today)) return t("היום");
  if (dayKey(date) === dayKey(yesterday)) return t("אתמול");
  return `${date.getDate()}.${date.getMonth() + 1}`;
}

export default function MatchChat() {
  const { matchId } = useParams();
  const { t } = useLanguage();
  const navigate = useNavigate();

  const [chat, setChat] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);
  // Only scroll to the newest message when there is a newer one, so a poll
  // doesn't yank the view while someone is reading back.
  const lastIdRef = useRef(null);

  const load = useCallback(
    (quiet) => {
      api
        .getMatchChat(matchId)
        .then(setChat)
        .catch((err) => {
          if (!quiet) setError(err.message);
        });
    },
    [matchId]
  );

  useEffect(() => {
    load(false);
    const timer = setInterval(() => load(true), POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  useEffect(() => {
    const newest = chat?.messages?.length ? chat.messages[chat.messages.length - 1].id : null;
    if (newest !== lastIdRef.current) {
      lastIdRef.current = newest;
      endRef.current?.scrollIntoView({ block: "end" });
    }
  }, [chat]);

  async function handleSend(e) {
    e.preventDefault();
    const body = draft.trim();
    if (!body || sending) return;
    setSending(true);
    setError("");
    try {
      await api.sendMatchMessage(matchId, body);
      setDraft("");
      load(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  if (error && !chat) {
    return (
      <div className="chat">
        <div className="chat-head">
          <button type="button" className="chat-back" onClick={() => navigate(-1)} aria-label={t("חזרה")}>
            <ChevronIcon aria-hidden="true" />
          </button>
        </div>
        <p className="error">{t(error)}</p>
      </div>
    );
  }

  if (!chat) {
    return (
      <div className="chat">
        <div className="chat-head">
          <button type="button" className="chat-back" onClick={() => navigate(-1)} aria-label={t("חזרה")}>
            <ChevronIcon aria-hidden="true" />
          </button>
        </div>
        <SkeletonBar width={200} height={28} style={{ marginTop: 18 }} />
      </div>
    );
  }

  let lastDay = null;
  let lastSender = null;
  const facing = detailOpponent(chat);
  // Four people in a doubles chat: which side a bubble sits on no longer says
  // who wrote it, so the name goes above the line.
  const namesNeeded = facing.people.length > 1;

  return (
    <div className="chat">
      <div className="chat-head">
        <button type="button" className="chat-back" onClick={() => navigate(-1)} aria-label={t("חזרה")}>
          <ChevronIcon aria-hidden="true" />
        </button>
        {facing.one ? (
          <button
            type="button"
            className="chat-who"
            onClick={() => navigate(`/players/${facing.one.id}`)}
          >
            <Avatar name={facing.one.name} photoUrl={facing.one.photo_url} size={32} />
            <span className="chat-who-name" dir="auto" style={{ unicodeBidi: "isolate" }}>
              {facing.one.name}
            </span>
          </button>
        ) : (
          <div className="chat-who chat-who--pair">
            <span className="chat-who-faces">
              {facing.people.map((p) => (
                <Avatar key={p.id} name={p.name} photoUrl={p.photo_url} size={28} />
              ))}
            </span>
            <span className="chat-who-name" dir="auto" style={{ unicodeBidi: "isolate" }}>
              {facing.label}
            </span>
          </div>
        )}
      </div>

      {/* Reached from "invitation accepted", where the next thing owed is a
          time. The banner stays until there is one, and leads to the screen
          that sets it — so the conversation has somewhere to land. */}
      {!chat.scheduled_at && chat.can_send && (
        <div className="chat-sort">
          <span className="chat-sort-text" dir="auto">
            {t("דברו עם {name} כדי לקבוע שעה למשחק", {
              name: facing.one?.name || facing.label,
            })}
          </span>
          <button
            type="button"
            className="chat-sort-btn"
            onClick={() => navigate(`/matches/${matchId}/schedule`)}
          >
            {t("קבעו זמן")}
          </button>
        </div>
      )}

      <div className="chat-scroll">
        {chat.messages.length === 0 && (
          <p className="chat-empty">
            {t("אין עדיין הודעות. אפשר לכתוב מתי נוח, איפה משחקים, או שאתם בדרך.")}
          </p>
        )}

        {chat.messages.map((m) => {
          const at = new Date(m.created_at);
          const day = dayKey(at);
          const showDay = day !== lastDay;
          // Consecutive lines from the same person on the same day read as one
          // turn in the conversation, so only the first of them is labelled.
          const showWho = showDay || m.sender_id !== lastSender;
          lastDay = day;
          lastSender = m.sender_id;
          return (
            <div key={m.id}>
              {showDay && <div className="chat-day">{dayLabel(at, t)}</div>}
              <div className={`chat-line${m.mine ? " is-mine" : ""}${showWho ? " is-first" : ""}`}>
                {namesNeeded && showWho && !m.mine && (
                  /* <bdi> rather than dir="auto": the name has to sit on the
                     page's own side (right in Hebrew) while a Latin name
                     inside it still reads left to right. dir="auto" turned the
                     whole line LTR and pushed the name away from its bubble. */
                  <span className="chat-sender">
                    <bdi>{m.sender_name}</bdi>
                  </span>
                )}
                <div className="chat-bubble">
                  <span className="chat-body" dir="auto">
                    {m.body}
                  </span>
                  <span className="chat-time" dir="ltr">
                    {hhmm(at)}
                  </span>
                </div>
              </div>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>

      {error && <p className="chat-error error">{t(error)}</p>}

      {chat.can_send ? (
        <form className="chat-compose" onSubmit={handleSend}>
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={t("הודעה")}
            aria-label={t("הודעה")}
          />
          <button type="submit" className="chat-send" disabled={sending || !draft.trim()}>
            {t("שלח")}
          </button>
        </form>
      ) : (
        <p className="chat-closed">{t("המשחק נסגר, והצ'אט איתו. ההודעות נשמרו.")}</p>
      )}
    </div>
  );
}
