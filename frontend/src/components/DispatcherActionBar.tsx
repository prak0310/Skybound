import { useEffect } from "react";
import { useAppStore } from "../api/store";

export default function DispatcherActionBar() {
  const incidentId = useAppStore((s) => s.incidentId);
  const wsStatus = useAppStore((s) => s.wsStatus);
  const recUnits = useAppStore((s) => s.dispatchRec?.units || []);
  const dispatchAction = useAppStore((s) => s.dispatchAction);
  const requestVerification = useAppStore((s) => s.requestVerification);
  const addNote = useAppStore((s) => s.addNote);

  const canAct = Boolean(incidentId) && wsStatus === "connected";

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!canAct) return;
      if (event.key === "F1") {
        event.preventDefault();
        void dispatchAction("DISPATCH", { units: recUnits.length ? recUnits : ["POLICE", "EMS"] });
      } else if (event.key === "F5") {
        event.preventDefault();
        void dispatchAction("DISPATCH", { units: ["POLICE"] });
      } else if (event.key === "F6") {
        event.preventDefault();
        void dispatchAction("DISPATCH", { units: ["EMS"] });
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [canAct, dispatchAction, recUnits]);

  return (
    <div className="card dispatch-action-bar">
      <div className="action-bar-title-row">
        <h3>Dispatcher Action Bar</h3>
        <span className="pill">Fast keys: F1 Dispatch • F5 Police • F6 EMS</span>
      </div>
      <div className="action-bar-buttons">
        <button
          type="button"
          className="btn primary emergency-btn"
          disabled={!canAct}
          onClick={() => void dispatchAction("DISPATCH", { units: recUnits.length ? recUnits : ["POLICE", "EMS"] })}
        >
          Dispatch Units (F1)
        </button>
        <button
          type="button"
          className="btn action-police-btn"
          disabled={!canAct}
          onClick={() => void dispatchAction("DISPATCH", { units: ["POLICE"] })}
        >
          Send Police (F5)
        </button>
        <button
          type="button"
          className="btn action-ems-btn"
          disabled={!canAct}
          onClick={() => void dispatchAction("DISPATCH", { units: ["EMS"] })}
        >
          Send EMS (F6)
        </button>
        <button
          type="button"
          className="btn"
          disabled={!canAct}
          onClick={() => void requestVerification()}
        >
          Request Verification
        </button>
        <button
          type="button"
          className="btn"
          disabled={!canAct}
          onClick={() => void addNote("Dispatcher action bar note captured.")}
        >
          Add Note
        </button>
      </div>
    </div>
  );
}
