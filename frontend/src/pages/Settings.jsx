import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../AuthContext.jsx";
import { useLanguage } from "../LanguageContext.jsx";
import { useSport } from "../SportContext.jsx";
import { getExistingSubscription, isPushSupported, subscribeToPush, unsubscribeFromPush } from "../push.js";
import Toggle from "../Toggle.jsx";
import RatingQuestionnaire from "../RatingQuestionnaire.jsx";
import PhotoPicker from "../PhotoPicker.jsx";
import Avatar from "../Avatar.jsx";
import {
  BellIcon,
  BlockIcon,
  CalendarIcon,
  ChatIcon,
  ChevronIcon,
  CloseIcon,
  PersonIcon,
  PinIcon,
  RanksIcon,
  SearchIcon,
  SettingsIcon,
  TennisIcon,
  TrophyIcon,
} from "../Icons.jsx";
import { monthName } from "../matchUtils.js";

const PROVISIONAL_MATCHES = 3;

function monthAbbrev(dateStr, t) {
  if (!dateStr) return "";
  const date = new Date(dateStr);
  return `${monthName(date, t)} ${date.getFullYear()}`;
}

/* 200b — the settings screen.
   What was a column of undifferentiated rows is now the player first (their
   face, their name, where they play), then the four settings they actually
   change, then everything else grouped and quiet.

   The four tiles are bound to real data only. The mockup shows Availability
   and Home courts; this app has neither, and a tile that reads "Evenings ·
   Sat" for everybody would be a lie printed in a box. The four it does have
   are the level, the area, the travel radius and the sports. */

function Tile({ icon, label, value, highlighted = false, onClick }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      type={onClick ? "button" : undefined}
      className={`st-tile${highlighted ? " is-key" : ""}`}
      onClick={onClick}
    >
      <span className="st-tile-icon" aria-hidden="true">
        {icon}
      </span>
      <span className="st-tile-body">
        <span className="st-tile-label">{label}</span>
        <span className="st-tile-value" dir="auto">
          {value}
        </span>
      </span>
    </Tag>
  );
}

function Group({ label, children }) {
  return (
    <section className="st-group">
      <h2 className="st-group-label">{label}</h2>
      <div className="st-list">{children}</div>
    </section>
  );
}

function Row({ icon, title, sub, value, onClick, right, danger = false }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      type={onClick ? "button" : undefined}
      className={`st-row${danger ? " is-danger" : ""}`}
      onClick={onClick}
    >
      <span className="st-row-icon" aria-hidden="true">
        {icon}
      </span>
      <span className="st-row-body">
        <span className="st-row-title">{title}</span>
        {sub && <span className="st-row-sub">{sub}</span>}
      </span>
      {right ?? (
        <span className="st-row-end">
          {value && (
            <span className="st-row-value" dir="auto">
              {value}
            </span>
          )}
          {onClick && !danger && <ChevronIcon className="st-row-chev" aria-hidden="true" />}
        </span>
      )}
    </Tag>
  );
}

export default function Settings() {
  const { user, updateUser, logout } = useAuth();
  const { t, language, setLanguage } = useLanguage();
  const { selectedSportId, sports } = useSport();
  const navigate = useNavigate();
  const [myRatings, setMyRatings] = useState([]);
  const [retaking, setRetaking] = useState(false);
  // Arriving from the profile page's "edit profile" opens it already open:
  // the tap was the request, and a second one to repeat it is a toll.
  const [searchParams] = useSearchParams();
  const [editing, setEditing] = useState(searchParams.get("edit") === "1");
  const [settingPassword, setSettingPassword] = useState(false);
  // Who this player has blocked, and the one way back from it.
  const [blocked, setBlocked] = useState([]);
  const [showBlocked, setShowBlocked] = useState(false);

  useEffect(() => {
    api.listBlocks().then(setBlocked).catch(() => setBlocked([]));
  }, []);

  async function unblock(userId) {
    try {
      await api.unblockPlayer(userId);
      setBlocked((rows) => rows.filter((r) => r.user.id !== userId));
    } catch {
      /* the row stays; trying again is the retry */
    }
  }
  const [loggingOut, setLoggingOut] = useState(false);

  function reloadRatings() {
    api.myRatings().then(setMyRatings).catch(() => {});
  }

  useEffect(() => {
    reloadRatings();
  }, []);

  function handleLogout() {
    logout();
    navigate("/signin");
  }

  const sportName = sports.find((s) => s.id === selectedSportId)?.name;
  const myRating = myRatings.find((r) => r.sport_id === selectedSportId) || null;
  // The sports this player is actually rated in — not the six the table holds.
  const mySports = sports
    .filter((s) => myRatings.some((r) => r.sport_id === s.id))
    .map((s) => t(s.name));

  const since = user?.created_at ? monthAbbrev(user.created_at, t) : null;
  // The city's own name in the language being read: the account stores the
  // Hebrew one, and the English screen should not show it.
  const areaLabel = (language === "en" ? user?.area_en : user?.area) || user?.area || "";
  const subLine = [areaLabel, since && t("חבר/ה מאז {month}", { month: since })]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="st">
      <div className="st-top">
        <button
          type="button"
          className="st-back"
          onClick={() => navigate(-1)}
          aria-label={t("חזרה")}
        >
          <ChevronIcon aria-hidden="true" />
        </button>
        <button type="button" className="st-edit" onClick={() => setEditing((v) => !v)}>
          {editing ? t("סיום") : t("עריכת פרופיל")}
        </button>
      </div>

      {/* 202a: the profile page owns the big hero now — two screens opening
          with the same face, name and "member since" was one too many. */}
      <header className="st-head">
        <h1 className="st-title">{t("הגדרות")}</h1>
        {subLine && <p className="st-sub">{subLine}</p>}
      </header>

      {/* The editor the "edit profile" button opens, in place rather than on
          a screen of its own: three fields and a photo do not need one. */}
      {editing && (
        <div className="st-editor">
          <PhotoPicker />
          <IdentityRow
            label={t("שם")}
            value={user?.name}
            required
            onSave={async (v) => updateUser(await api.updateProfile({ name: v }))}
          />
          {/* A city off the list, not free text. The old field accepted
              anything — including a street address, which other players read
              on the partner and friendly screens. */}
          <CityRow user={user} updateUser={updateUser} />
          <IdentityRow
            label={t("רדיוס נסיעה")}
            value={user?.travel_radius_km}
            type="number"
            unit="KM"
            placeholder={t("לא הוגדר")}
            onSave={async (v) =>
              updateUser(
                await api.updateProfile({ travel_radius_km: v === null ? null : Number(v) })
              )
            }
          />
        </div>
      )}

      <div className="st-tiles">
        <Tile
          highlighted
          icon={<RanksIcon />}
          label={`${sportName ? t(sportName) : ""} ${t("רמה")}`.trim()}
          value={myRating ? `NTRP ${myRating.level.toFixed(1)}` : t("לא מדורג")}
          onClick={() => setRetaking(true)}
        />
        <Tile
          highlighted
          icon={<PinIcon />}
          label={t("אזור")}
          value={areaLabel || t("לא הוגדר")}
          onClick={() => setEditing(true)}
        />
        <Tile
          icon={<SearchIcon />}
          label={t("רדיוס נסיעה")}
          value={
            user?.travel_radius_km != null
              ? t("{n} ק״מ", { n: user.travel_radius_km })
              : t("לא הוגדר")
          }
          onClick={() => setEditing(true)}
        />
        <Tile
          icon={<TennisIcon />}
          label={t("ענפים")}
          value={mySports.length ? mySports.join(" · ") : t("לא מדורג")}
        />
      </div>

      <Group label={t("NOTIFICATIONS")}>
        <NotificationsSection user={user} updateUser={updateUser} />
      </Group>

      <Group label={t("כללי")}>
        <Row
          icon={<ChatIcon />}
          title={t("שפה")}
          value={language === "en" ? "English" : "עברית"}
          onClick={() => setLanguage(language === "en" ? "he" : "en")}
        />
        <Row
          icon={<PersonIcon />}
          title={t("אימייל")}
          sub={user?.google_sub ? t("מחשבון Google") : null}
          value={user?.email}
        />
        <Row
          icon={<SettingsIcon />}
          title={t("הגדרת סיסמה")}
          sub={t("סיסמה נוספת לחשבון, למקרה שההתחברות עם Google לא עובדת.")}
          onClick={() => setSettingPassword((v) => !v)}
        />
        {settingPassword && <PasswordSection />}
        <Row
          icon={<BlockIcon />}
          title={t("שחקנים חסומים")}
          sub={
            blocked.length === 0
              ? t("אין")
              : blocked.length === 1
                ? t("שחקן אחד")
                : t("{n} שחקנים", { n: blocked.length })
          }
          onClick={() => setShowBlocked((v) => !v)}
        />
        {showBlocked && (
          <div className="st-blocked">
            {blocked.length === 0 ? (
              <p className="st-blocked-empty">{t("לא חסמת אף אחד.")}</p>
            ) : (
              blocked.map((row) => (
                <div className="st-blocked-row" key={row.user.id}>
                  <Avatar name={row.user.name} photoUrl={row.user.photo_url} size={30} />
                  <span className="st-blocked-name">
                    <bdi>{row.user.name}</bdi>
                  </span>
                  <button
                    type="button"
                    className="st-unblock"
                    onClick={() => unblock(row.user.id)}
                  >
                    {t("ביטול חסימה")}
                  </button>
                </div>
              ))
            )}
          </div>
        )}
        <LeaveLeagueRow />
        <Row
          icon={<CloseIcon />}
          title={t("התנתקות")}
          danger
          onClick={() => setLoggingOut(true)}
        />
        <EndActionsRow />
      </Group>

      <div className="st-legal">
        <Link to="/privacy">{t("מדיניות פרטיות")}</Link>
        <span aria-hidden="true">·</span>
        <Link to="/terms">{t("תנאי שימוש")}</Link>
      </div>

      {loggingOut && (
        <div className="confirm-sheet-overlay" onClick={() => setLoggingOut(false)}>
          <div className="confirm-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-sheet-handle" />
            <div className="confirm-sheet-title">{t("להתנתק?")}</div>
            <p className="add-round-subtitle">{t("תצטרכו להתחבר שוב כדי לחזור.")}</p>
            <div className="add-round-actions">
              <button
                type="button"
                className="confirm-sheet-btn-confirm confirm-sheet-btn-danger"
                onClick={handleLogout}
              >
                {t("התנתקות")}
              </button>
              <button
                type="button"
                className="link-btn add-round-cancel"
                onClick={() => setLoggingOut(false)}
              >
                {t("ביטול")}
              </button>
            </div>
          </div>
        </div>
      )}

      {retaking && selectedSportId && (
        <RatingQuestionnaire
          retake
          sportId={selectedSportId}
          sportName={sportName}
          onClose={() => {
            setRetaking(false);
            reloadRatings();
          }}
        />
      )}
    </div>
  );
}

/* A second way into your own account. An account opened with Google has no
   password, so the morning Google will not let you in — a blocked popup, a
   browser that eats third-party frames, an account your school manages —
   there is no other door. This builds one, and asks for no current password:
   whoever is holding a valid token has already proved who they are, which is
   the same reasoning the deletion row below uses. */
function PasswordSection() {
  const { t } = useLanguage();
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");

  async function save(e) {
    e.preventDefault();
    if (password.length < 8) {
      setError("הסיסמה חייבת להכיל 8 תווים לפחות");
      return;
    }
    setError("");
    setSaving(true);
    try {
      await api.setPassword(password);
      setPassword("");
      setDone("הסיסמה נשמרה");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="settings-password" onSubmit={save}>
      <p className="settings-password-note">
        {t("סיסמה נוספת לחשבון, למקרה שההתחברות עם Google לא עובדת.")}
      </p>
      <input
        className="signfield-input"
        type="password"
        autoComplete="new-password"
        dir="ltr"
        placeholder={t("סיסמה חדשה")}
        value={password}
        onChange={(e) => {
          setPassword(e.target.value);
          setDone("");
        }}
      />
      {error && <p className="signfield-error">{t(error)}</p>}
      {done && <p className="settings-password-done">{t(done)}</p>}
      <button type="submit" className="btn-secondary btn-small" disabled={saving || !password}>
        {t("שמור סיסמה")}
      </button>
    </form>
  );
}

// settings114b.md — a row with a label + a value that becomes an editable
// input in place when tapped, saving automatically on blur (no Save button).
/* The area, as a city. It is the one identity field other players read, so
   it is the one that cannot be a text box: a list keeps "תל אביב", "ת״א" and
   "Tel Aviv" one place, and keeps a street address out of it entirely. */
function CityRow({ user, updateUser }) {
  const { t, language } = useLanguage();
  const [cities, setCities] = useState([]);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .cities()
      .then((data) => setCities(data?.cities ?? []))
      .catch(() => setCities([]));
  }, []);

  const label = (city) => (language === "en" ? city.name_en : city.name_he);
  const current =
    (language === "en" ? user?.area_en : user?.area) || user?.area || t("לא הוגדר");

  // Both names, always, whichever language the reader is in — somebody who
  // reads the app in English still types "חיפה" half the time. Apostrophes
  // come off both sides: nobody types the one in "Be'er Sheva".
  const loose = (text) => String(text || "").toLowerCase().replace(/['’״׳]/g, "");
  const needle = loose(query.trim());
  const shown = needle
    ? cities.filter((c) => loose(c.name_he).includes(needle) || loose(c.name_en).includes(needle))
    : cities;

  async function choose(cityId) {
    setBusy(true);
    try {
      updateUser(await api.updateProfile({ city_id: cityId }));
      setOpen(false);
      setQuery("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="settings-id-row st-cityrow">
      <button type="button" className="st-cityrow-head" onClick={() => setOpen((v) => !v)}>
        <span className="settings-id-label">{t("אזור")}</span>
        <span className="settings-id-value" dir="auto">
          {current}
        </span>
      </button>

      {open && (
        <div className="st-citypick">
          <input
            className="st-citysearch"
            type="search"
            value={query}
            autoFocus
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("חיפוש עיר")}
          />
          <div className="st-citylist">
            {shown.map((city) => (
              <button
                type="button"
                key={city.id}
                className={`st-cityopt${user?.city_id === city.id ? " on" : ""}`}
                disabled={busy}
                onClick={() => choose(city.id)}
              >
                {label(city)}
              </button>
            ))}
            {shown.length === 0 && <p className="st-blocked-empty">{t("לא נמצאה עיר")}</p>}
          </div>
          {user?.city_id && (
            <button
              type="button"
              className="st-cityclear"
              disabled={busy}
              onClick={() => choose(null)}
            >
              {t("ניקוי")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function IdentityRow({ label, value, placeholder, unit, type = "text", required, onSave }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const { t } = useLanguage();

  function startEdit() {
    setDraft(value != null ? String(value) : "");
    setError("");
    setEditing(true);
  }

  async function commit() {
    const current = value != null ? String(value) : "";
    const next = draft.trim();
    setEditing(false);
    if (next === current || (required && next === "")) return;
    setSaving(true);
    setError("");
    try {
      await onSave(next === "" ? null : next);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter") e.currentTarget.blur();
    if (e.key === "Escape") setEditing(false);
  }

  const displayValue = value != null && value !== "" ? `${value}${unit ? ` ${unit}` : ""}` : placeholder;

  return (
    <div className="settings-detail-row">
      <span className="settings-id-label">{label}</span>
      {editing ? (
        <input
          className="settings-id-input"
          type={type}
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={handleKeyDown}
          dir={type === "number" ? "ltr" : undefined}
        />
      ) : (
        <button type="button" className="settings-id-value" onClick={startEdit} disabled={saving}>
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>{displayValue}</span>
        </button>
      )}
      {error && <p className="error">{t(error)}</p>}
    </div>
  );
}

/* The address is Google's, not ours — it arrives with the sign-in and there is
   nothing here to edit. Shown because knowing which account you are in is
   worth a line, and because a player with two Google addresses will want to
   check which one Rally knows them by. */
function NotificationsSection({ user, updateUser }) {
  const { t } = useLanguage();
  const [supported, setSupported] = useState(true);
  const [subscribed, setSubscribed] = useState(false);
  const [tested, setTested] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isPushSupported()) {
      setSupported(false);
      setLoading(false);
      return;
    }
    getExistingSubscription()
      .then((sub) => setSubscribed(!!sub))
      .finally(() => setLoading(false));
  }, []);

  async function togglePush() {
    setError("");
    setBusy(true);
    try {
      if (subscribed) {
        await unsubscribeFromPush();
        setSubscribed(false);
      } else {
        if (Notification.permission === "denied") {
          setError("ההתראות חסומות בדפדפן, יש לאשר אותן בהגדרות הדפדפן");
          return;
        }
        const permission = await Notification.requestPermission();
        if (permission !== "granted") {
          setError("צריך לאשר התראות כדי להפעיל אותן");
          return;
        }
        await subscribeToPush();
        setSubscribed(true);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function savePref(fields) {
    setError("");
    try {
      updateUser(await api.updateNotificationPreferences(fields));
    } catch (err) {
      setError(err.message);
    }
  }

  // Whoever sets the keys up can't see someone else's phone, so the only way
  // to know push actually arrives is to ask for one.
  async function sendTest() {
    setError("");
    setTested("");
    setBusy(true);
    try {
      const data = await api.testPush();
      setTested(data.message);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {supported && !loading && (
        <Row
          icon={<BellIcon />}
          title={t("התראות במכשיר")}
          right={
            <Toggle
              className="st-toggle"
              checked={subscribed}
              onChange={togglePush}
              disabled={busy}
              label={t("התראות במכשיר")}
            />
          }
        />
      )}

      {subscribed && (
        <Row
          icon={<BellIcon />}
          title={tested ? t(tested) : t("בדיקת התראה")}
          right={
            <button type="button" className="st-row-btn" onClick={sendTest} disabled={busy}>
              {t("שלח")}
            </button>
          }
        />
      )}

      {/* There used to be a "result to confirm" row here: a toggle that was
          checked, disabled and locked, with an empty onChange. It existed to
          say that those always arrive, but a switch nobody can move reads as
          a broken control. The rows below are the only real choices. */}
      <Row
        icon={<CalendarIcon />}
        title={t("הצעות שעה")}
        right={
          <Toggle
            className="st-toggle"
            checked={!!user?.notify_time_proposals}
            onChange={(v) => savePref({ time_proposals: v })}
            label={t("הצעות שעה")}
          />
        }
      />

      <Row
        icon={<TrophyIcon />}
        title={t("פתיחת מחזור")}
        right={
          <Toggle
            className="st-toggle"
            checked={!!user?.notify_round_opens}
            onChange={(v) => savePref({ round_opens: v })}
            label={t("פתיחת מחזור")}
          />
        }
      />

      <QuietHoursRow user={user} onSave={savePref} />

      {error && <p className="st-error">{t(error)}</p>}
    </>
  );
}

function QuietHoursRow({ user, onSave }) {
  const { t } = useLanguage();
  const [editing, setEditing] = useState(false);
  const from = user?.quiet_hours_from || "22:00";
  const to = user?.quiet_hours_to || "08:00";
  const [draftFrom, setDraftFrom] = useState(from);
  const [draftTo, setDraftTo] = useState(to);

  function startEdit() {
    setDraftFrom(from);
    setDraftTo(to);
    setEditing(true);
  }

  async function commit(nextFrom, nextTo) {
    setEditing(false);
    if (nextFrom === from && nextTo === to) return;
    await onSave({ quiet_from: nextFrom, quiet_to: nextTo });
  }

  // Only commit when focus leaves BOTH time inputs, not when tabbing from
  // one to the other within the same row.
  function handleGroupBlur(e) {
    if (e.currentTarget.contains(e.relatedTarget)) return;
    commit(draftFrom, draftTo);
  }

  return (
    <Row
      icon={<CalendarIcon />}
      title={t("שעות שקט")}
      right={
        editing ? (
          <div className="settings-quiet-edit" dir="ltr" onBlur={handleGroupBlur}>
            <input type="time" value={draftFrom} onChange={(e) => setDraftFrom(e.target.value)} autoFocus />
            <span aria-hidden="true">→</span>
            <input type="time" value={draftTo} onChange={(e) => setDraftTo(e.target.value)} />
          </div>
        ) : (
          <button type="button" className="st-row-btn" onClick={startEdit} dir="ltr">
            {from} → {to}
          </button>
        )
      }
    />
  );
}

// settings114b.md — t("יציאה מליגה"): one league leaves directly to the
// confirm sheet, two or more show a small pick list first (same pattern as
// the tabbar's single-vs-multi open-item routing).
function LeaveLeagueRow() {
  const { t } = useLanguage();
  const { user } = useAuth();
  const [leagues, setLeagues] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [picking, setPicking] = useState(false);
  const [target, setTarget] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .myLeagues()
      .then((data) => {
        setLeagues(data);
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
  }, [user.id]);

  function handleClick() {
    setError("");
    if (leagues.length === 1) {
      setTarget(leagues[0]);
    } else if (leagues.length > 1) {
      setPicking(true);
    }
  }

  async function confirmLeave() {
    setBusy(true);
    setError("");
    try {
      await api.leaveLeague(target.id);
      setLeagues((prev) => prev.filter((l) => l.id !== target.id));
      setTarget(null);
      setPicking(false);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  if (loaded && leagues.length === 0) return null;

  return (
    <>
      <Row icon={<TrophyIcon />} title={t("עזיבת ליגה")} onClick={handleClick} />

      {picking && !target && (
        <div className="confirm-sheet-overlay" onClick={() => setPicking(false)}>
          <div className="confirm-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-sheet-handle" />
            <div className="confirm-sheet-title">{t("עזיבת ליגה")}</div>
            <div className="settings-league-pick-list">
              {leagues.map((l) => (
                <button
                  key={l.id}
                  type="button"
                  className="settings-league-pick-row"
                  onClick={() => {
                    setPicking(false);
                    setTarget(l);
                  }}
                >
                  <span dir="auto" style={{ unicodeBidi: "isolate" }}>{l.name}</span>
                </button>
              ))}
            </div>
            <button type="button" className="link-btn add-round-cancel" onClick={() => setPicking(false)}>
              {t("ביטול")}
            </button>
          </div>
        </div>
      )}

      {target && (
        <div className="confirm-sheet-overlay" onClick={() => setTarget(null)}>
          <div className="confirm-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-sheet-handle" />
            <div className="confirm-sheet-title">{t("לצאת מהליגה?")}</div>
            <p className="add-round-subtitle">
              {target.created_by === user.id
                ? t("תמשיך לנהל את הליגה כרגיל, פשוט לא תהיה בה כשחקן.")
                : t("התוצאות שלך יישארו בטבלה עד סוף המחזור. כדי לחזור תצטרך הזמנה חדשה.")}
            </p>
            {error && <p className="error">{t(error)}</p>}
            <div className="add-round-actions">
              <button
                type="button"
                className="confirm-sheet-btn-confirm confirm-sheet-btn-danger"
                onClick={confirmLeave}
                disabled={busy}
              >
                {busy ? t("יוצא...") : t("יציאה מהליגה")}
              </button>
              <button type="button" className="link-btn add-round-cancel" onClick={() => setTarget(null)}>
                {t("ביטול")}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

// Deleting the account. Signing out is its own row above; this one keeps the
// line, no danger button or dedicated "danger zone".
function EndActionsRow() {
  const { t } = useLanguage();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [deleting, setDeleting] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function openDelete() {
    setConfirmation("");
    setError("");
    setDeleting(true);
  }

  async function handleDeleteSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.deleteAccount(confirmation);
      logout();
      navigate("/signin");
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  }

  return (
    <>
      <Row icon={<CloseIcon />} title={t("מחיקת החשבון")} danger onClick={openDelete} />

      {deleting && (
        <form onSubmit={handleDeleteSubmit} style={{ marginTop: 14 }}>
          <p className="error">
            {t(
              "הפעולה בלתי הפיכה. החשבון שלך יימחק, ולא תוכל/י להתחבר אליו שוב. משחקים שכבר הושלמו יישארו בהיסטוריה של היריבים שלך, בלי הפרטים האישיים שלך."
            )}
          </p>
          {/* No password to ask for. Typing the address out is what makes
              this a decision rather than a mis-tap. */}
          <label>
            {t("הקלידו {email} כדי לאשר", { email: user?.email || "" })}
            <input
              type="email"
              autoComplete="off"
              dir="ltr"
              value={confirmation}
              onChange={(e) => setConfirmation(e.target.value)}
              required
            />
          </label>
          {error && <p className="error">{t(error)}</p>}
          <div className="inline-form">
            <button type="submit" className="btn-primary btn-danger" disabled={submitting}>
              {submitting ? t("מוחק...") : t("מחק את החשבון שלי לצמיתות")}
            </button>
            <button type="button" className="link-btn" onClick={() => setDeleting(false)}>
              {t("ביטול")}
            </button>
          </div>
        </form>
      )}
    </>
  );
}
