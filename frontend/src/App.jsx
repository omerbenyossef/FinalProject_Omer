import { useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Layout from "./Layout.jsx";
import Splash from "./Splash.jsx";
import { SplashProvider } from "./SplashContext.jsx";
import Loading from "./Loading.jsx";
import { useAuth } from "./AuthContext.jsx";
import SignIn from "./pages/SignIn.jsx";
import SignUp from "./pages/SignUp.jsx";
import ForgotPassword from "./pages/ForgotPassword.jsx";
import ResetPassword from "./pages/ResetPassword.jsx";
import Leagues from "./pages/Leagues.jsx";
import Play from "./pages/Play.jsx";
import OpenGames from "./pages/OpenGames.jsx";
import OpenGameNew from "./pages/OpenGameNew.jsx";
import PairPage from "./pages/PairPage.jsx";
import OpenLeagues from "./pages/OpenLeagues.jsx";
import LeaguePreview from "./pages/LeaguePreview.jsx";
import FriendlyNew from "./pages/FriendlyNew.jsx";
import FriendlyInvite from "./pages/FriendlyInvite.jsx";
import LeagueDetail from "./pages/LeagueDetail.jsx";
import LeagueManage from "./pages/LeagueManage.jsx";
import RoundDetail from "./pages/RoundDetail.jsx";
import LeagueRounds from "./pages/LeagueRounds.jsx";
import Home from "./pages/Home.jsx";
import OpenMatches from "./pages/OpenMatches.jsx";
import PendingConfirm from "./pages/PendingConfirm.jsx";
import RescheduleRound from "./pages/RescheduleRound.jsx";
import MyProfile from "./pages/MyProfile.jsx";
import Notifications from "./pages/Notifications.jsx";
import Invites from "./pages/Invites.jsx";
import Rankings from "./pages/Rankings.jsx";
import Settings from "./pages/Settings.jsx";
import HeadToHead from "./pages/HeadToHead.jsx";
import PlayerProfile from "./pages/PlayerProfile.jsx";
import ProposeSchedule from "./pages/ProposeSchedule.jsx";
import NewMatch from "./pages/NewMatch.jsx";
import Partners from "./pages/Partners.jsx";
import LeagueInvite from "./pages/LeagueInvite.jsx";
import PairInvite from "./pages/PairInvite.jsx";
import LegalPage from "./pages/LegalPage.jsx";
import MatchSchedule from "./pages/MatchSchedule.jsx";
import MatchChat from "./pages/MatchChat.jsx";
import ConfirmResult from "./pages/ConfirmResult.jsx";
import CorrectScore from "./pages/CorrectScore.jsx";
import Operator from "./pages/Operator.jsx";
import AdminDirectory from "./pages/AdminDirectory.jsx";
import { AdminReports, AdminReportDetail } from "./pages/AdminReports.jsx";

// loading138b.md: the app-wide Loading overlay already covers this whole
// window (it's the same auth loading flag), so there's nothing useful to
// paint here — rendering nothing avoids a flash of stale skeleton content
// underneath it. The early return still matters: without it, `!user`
// would be true for an instant even for an already-logged-in visitor
// (their token just hasn't been validated yet) and this would redirect
// them to /signin prematurely.
function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return null;
  }
  if (!user) {
    const redirectTo = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/signin?redirect=${redirectTo}`} replace />;
  }
  return children;
}

// /signup is gone, but links to it are not: a friendly invitation sent months
// ago still carries one. Hand the whole query string over so ?friendly= and
// ?redirect= survive the hop.
function SignUpRedirect() {
  const location = useLocation();
  return <Navigate to={`/signin${location.search}`} replace />;
}

// operatoroverview113a.md — internal-only screen, gated on the operator account
function AdminRoute({ children }) {
  const { user, loading } = useAuth();
  if (loading) {
    return null;
  }
  if (!user) {
    return <Navigate to="/signin" replace />;
  }
  if (!user.is_admin) {
    return <Navigate to="/profile" replace />;
  }
  return children;
}

export default function App() {
  // Plain component state, not localStorage — the splash is meant to run
  // on every cold start of the app, never on an in-app route navigation
  // (this state lives for the lifetime of this mount, same as the rest of
  // the app shell). Layout/Routes mount immediately underneath so auth and
  // data fetching aren't blocked waiting on the animation.
  const { loading: authLoading } = useAuth();
  const [showSplash, setShowSplash] = useState(true);
  const [showLoading, setShowLoading] = useState(false);

  // loading138b.md: splash always plays its fixed 2.6s regardless of
  // whether auth has resolved yet; only if it's still pending once splash
  // ends does the loading screen pick up and cover the gap until it is.
  function handleSplashDone() {
    setShowSplash(false);
    if (authLoading) setShowLoading(true);
  }

  return (
    <SplashProvider value={!showSplash && !showLoading}>
      {showSplash && <Splash onDone={handleSplashDone} />}
      {showLoading && <Loading ready={!authLoading} onDone={() => setShowLoading(false)} />}
      <Layout>
      <Routes>
        <Route path="/" element={<Navigate to="/profile" replace />} />
        {/* Readable without an account: Google checks them before it will
            publish the sign-in, and someone deciding whether to join has to be
            able to read them before they have an account to read them with. */}
        <Route path="/privacy" element={<LegalPage doc="privacy" />} />
        <Route path="/terms" element={<LegalPage doc="terms" />} />
        <Route path="/signin" element={<SignIn />} />
        <Route path="/signup" element={<SignUp />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        {/* There is no sign-up screen any more — the Google button is both.
            The path stays because invite links carrying it are in people's
            chats, and the query string goes with them. */}
        <Route path="/signup" element={<SignUpRedirect />} />
        {/* Protected on purpose: a friend with no account is bounced to
            /signin?redirect=..., and the sign-up link there carries the same
            redirect — so they land back here, on the invitation, once they
            have an account instead of being handed a second one. */}
        <Route
          path="/friendly/invite/:token"
          element={
            <ProtectedRoute>
              <FriendlyInvite />
            </ProtectedRoute>
          }
        />
        {/* 205a — the middle tab. It was a hub of three tiles (189b), which
            answered "what kinds of game exist"; this answers "what do I do
            now", with my matches, the open games and my leagues as tabs. */}
        <Route
          path="/games"
          element={
            <ProtectedRoute>
              <Play />
            </ProtectedRoute>
          }
        />
        <Route
          path="/games/open"
          element={
            <ProtectedRoute>
              <OpenGames />
            </ProtectedRoute>
          }
        />
        <Route
          path="/games/open/new"
          element={
            <ProtectedRoute>
              <OpenGameNew />
            </ProtectedRoute>
          }
        />
        <Route path="/leagues" element={<Leagues />} />
        <Route
          path="/needs-you"
          element={
            <ProtectedRoute>
              <OpenMatches />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/open"
          element={
            <ProtectedRoute>
              <OpenLeagues />
            </ProtectedRoute>
          }
        />
        <Route
          path="/invites"
          element={
            <ProtectedRoute>
              <Invites />
            </ProtectedRoute>
          }
        />
        <Route
          path="/notifications"
          element={
            <ProtectedRoute>
              <Notifications />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/:leagueId/preview"
          element={
            <ProtectedRoute>
              <LeaguePreview />
            </ProtectedRoute>
          }
        />
        {/* 183b — the two ways to get a match when the league isn't offering
            one. Its own screen, reached from the empty week. */}
        <Route
          path="/new-match"
          element={
            <ProtectedRoute>
              <NewMatch />
            </ProtectedRoute>
          }
        />
        <Route
          path="/friendly/new"
          element={
            <ProtectedRoute>
              <FriendlyNew />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/:leagueId"
          element={
            <ProtectedRoute>
              <LeagueDetail />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/:leagueId/rounds"
          element={
            <ProtectedRoute>
              <LeagueRounds />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/:leagueId/rounds/:round"
          element={
            <ProtectedRoute>
              <RoundDetail />
            </ProtectedRoute>
          }
        />
        <Route
          path="/leagues/:leagueId/manage"
          element={
            <ProtectedRoute>
              <LeagueManage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/profile"
          element={
            <ProtectedRoute>
              <Home />
            </ProtectedRoute>
          }
        />
        {/* Admin only, on the server as well as here: /ops/directory answers
            403 to anyone else, so hiding the route is the lesser half of it. */}
        {/* Protected on purpose, exactly like a friendly invite: somebody
            with no account is bounced to /signin?redirect=... and lands back
            on the question once they have one. */}
        {/* The way into a private league. Protected like the pair invite, so
            somebody with no account signs in and lands back on the question. */}
        <Route
          path="/leagues/invite/:token"
          element={
            <ProtectedRoute>
              <LeagueInvite />
            </ProtectedRoute>
          }
        />
        <Route
          path="/pairs/:pairId"
          element={
            <ProtectedRoute>
              <PairPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/pairs/invite/:token"
          element={
            <ProtectedRoute>
              <PairInvite />
            </ProtectedRoute>
          }
        />
        <Route
          path="/partners"
          element={
            <ProtectedRoute>
              <Partners />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin"
          element={
            <AdminRoute>
              <AdminDirectory />
            </AdminRoute>
          }
        />
        <Route
          path="/admin/reports"
          element={
            <AdminRoute>
              <AdminReports />
            </AdminRoute>
          }
        />
        <Route
          path="/admin/reports/:playerId"
          element={
            <AdminRoute>
              <AdminReportDetail />
            </AdminRoute>
          }
        />
        <Route
          path="/ranks"
          element={
            <ProtectedRoute>
              <Rankings />
            </ProtectedRoute>
          }
        />
        <Route
          path="/head-to-head/:opponentId"
          element={
            <ProtectedRoute>
              <HeadToHead />
            </ProtectedRoute>
          }
        />
        <Route
          path="/players/:playerId"
          element={
            <ProtectedRoute>
              <PlayerProfile />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/schedule"
          element={
            <ProtectedRoute>
              <ProposeSchedule />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId"
          element={
            <ProtectedRoute>
              <MatchSchedule />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/chat"
          element={
            <ProtectedRoute>
              <MatchChat />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/reschedule"
          element={
            <ProtectedRoute>
              <RescheduleRound />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/pending"
          element={
            <ProtectedRoute>
              <PendingConfirm />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/confirm"
          element={
            <ProtectedRoute>
              <ConfirmResult />
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches/:matchId/correct"
          element={
            <ProtectedRoute>
              <CorrectScore />
            </ProtectedRoute>
          }
        />
        <Route
          path="/me"
          element={
            <ProtectedRoute>
              <MyProfile />
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings"
          element={
            <ProtectedRoute>
              <Settings />
            </ProtectedRoute>
          }
        />
        <Route
          path="/ops"
          element={
            <AdminRoute>
              <Operator />
            </AdminRoute>
          }
        />
      </Routes>
      </Layout>
    </SplashProvider>
  );
}
