import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import DispatcherConsolePage from "./pages/DispatcherConsolePage";
import IncidentsListPage from "./pages/IncidentsListPage";
import SettingsSimulatorPage from "./pages/SettingsSimulatorPage";
import LoginPage from "./pages/LoginPage";
import SignInPage from "./pages/SignInPage";
import { useAuth } from "./auth/AuthContext";

function RequireAuth({ children }: { children: JSX.Element }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="container">
        <div className="card">Checking authentication…</div>
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

export default function App() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const isAuthRoute = location.pathname === "/login" || location.pathname === "/signin";

  return (
    <div className="app">
      {!isAuthRoute && (
        <div className="topbar">
          <div className="brand">
            <div className="title">SignalSanctum</div>
            <div className="subtitle">Dispatch Copilot MVP (offline simulated)</div>
          </div>
          <div className="nav">
            <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : "")}>
              Console
            </NavLink>
            <NavLink to="/incidents" className={({ isActive }) => (isActive ? "active" : "")}>
              Incidents
            </NavLink>
            <NavLink to="/settings" className={({ isActive }) => (isActive ? "active" : "")}>
              Settings / Simulator
            </NavLink>
            {!user ? (
              <NavLink to="/login" className={({ isActive }) => (isActive ? "active" : "")}>
                Login
              </NavLink>
            ) : null}
          </div>
          {user && (
            <div className="nav">
              <div className="pill">
                <span className="mono" style={{ fontSize: 11 }}>
                  {user.email || user.uid}
                </span>
              </div>
              <button className="btn" onClick={() => logout()}>
                Sign out
              </button>
            </div>
          )}
        </div>
      )}

      <Routes>
        <Route
          path="/"
          element={
            <RequireAuth>
              <DispatcherConsolePage />
            </RequireAuth>
          }
        />
        <Route path="/home" element={<Navigate to="/" replace />} />
        <Route path="/incidents" element={<IncidentsListPage />} />
        <Route path="/settings" element={<SettingsSimulatorPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signin" element={<SignInPage />} />
      </Routes>
    </div>
  );
}

