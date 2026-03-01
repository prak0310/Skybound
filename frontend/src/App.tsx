import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import DispatcherConsolePage from "./pages/DispatcherConsolePage";
import IncidentsListPage from "./pages/IncidentsListPage";
import SettingsSimulatorPage from "./pages/SettingsSimulatorPage";

export default function App() {
  return (
    <div className="app">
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
        </div>
      </div>

      <Routes>
        <Route path="/" element={<DispatcherConsolePage />} />
        <Route path="/home" element={<Navigate to="/" replace />} />
        <Route path="/incidents" element={<IncidentsListPage />} />
        <Route path="/settings" element={<SettingsSimulatorPage />} />
      </Routes>
    </div>
  );
}

