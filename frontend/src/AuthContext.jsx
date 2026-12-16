import { createContext, useContext, useEffect, useState } from "react";
import { api } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem("token");
    if (!token) {
      setLoading(false);
      return;
    }

    // No timeout here on purpose. There used to be one: after 8 seconds this
    // declared the auth check finished with `user` still null, and
    // ProtectedRoute read that as "not signed in" and sent the player to the
    // sign-in screen — while their token was perfectly valid and the answer
    // was still on its way. The backend sleeps on the free tier and takes
    // 30-50 seconds to wake, which on a phone opened once a day is nearly
    // every time, and that is why signing in again became a habit. The
    // loading screen covers the wait and offers its own retry after 8
    // seconds; api.js gives up at 45 and the catch below handles that.
    api
      .me()
      .then((userData) => {
        setUser(userData);
        // The quiet renewal: push the token's expiry a month further out
        // whenever the one in hand is more than a day old, so a player who
        // keeps using Rally is never signed out mid-season. The server
        // answers null when there is nothing to do, and refuses once the
        // session is three months past the real sign-in — at which point
        // /auth/me has already failed and we are not here at all. A failure
        // changes nothing: the token we have still works.
        api
          .refreshToken()
          .then((res) => {
            if (res?.access_token) localStorage.setItem("token", res.access_token);
          })
          .catch(() => {});
        // Keep the stored language in step with the one this device reads in,
        // so pushes written on the server arrive in the right language.
        const chosen = localStorage.getItem("rally-language") || "he";
        if ((userData.language || "he") !== chosen) {
          api.updateProfile({ language: chosen }).catch(() => {});
        }
      })
      .catch((err) => {
        // Only a server that says "this token is not valid" is a reason to
        // throw it away. Anything else — a cold start that answered 502, a
        // dropped connection, a tunnel that ate the request — used to log the
        // player out for good, which is why signing in again became a habit.
        if (err?.status === 401 || err?.status === 403) {
          localStorage.removeItem("token");
          return;
        }
        // The token stays; the next load will try again.
      })
      .finally(() => {
        setLoading(false);
      });
  }, []);

  function loginWithToken(token, userData) {
    localStorage.setItem("token", token);
    setUser(userData);
  }

  function logout() {
    localStorage.removeItem("token");
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, loading, loginWithToken, logout, updateUser: setUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
