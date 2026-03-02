import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export default function LoginPage() {
  const { loginWithEmailPassword, loginWithGoogle } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await loginWithEmailPassword(email, password);
      navigate("/", { replace: true });
    } catch (err: any) {
      setError(err?.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const onGoogle = async () => {
    setError(null);
    setLoading(true);
    try {
      await loginWithGoogle();
      navigate("/", { replace: true });
    } catch (err: any) {
      setError(err?.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="container" style={{ maxWidth: 420, margin: "40px auto" }}>
      <div className="card">
        <h3>Sign in to SignalSanctum</h3>
        <form onSubmit={onSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <label htmlFor="email" className="muted" style={{ fontSize: 12 }}>
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              style={{
                padding: "8px 10px",
                borderRadius: 10,
                border: "1px solid var(--border)",
                background: "rgba(15, 23, 42, 0.6)",
                color: "var(--text)",
              }}
            />
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <label htmlFor="password" className="muted" style={{ fontSize: 12 }}>
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              style={{
                padding: "8px 10px",
                borderRadius: 10,
                border: "1px solid var(--border)",
                background: "rgba(15, 23, 42, 0.6)",
                color: "var(--text)",
              }}
            />
          </div>

          {error && (
            <div
              style={{
                marginTop: 4,
                padding: "6px 8px",
                borderRadius: 8,
                border: "1px solid rgba(239,68,68,0.5)",
                background: "rgba(239,68,68,0.12)",
                fontSize: 12,
              }}
            >
              {error}
            </div>
          )}

          <button type="submit" className="btn primary" disabled={loading} style={{ marginTop: 6 }}>
            {loading ? "Signing in..." : "Sign in"}
          </button>

          <button
            type="button"
            className="btn"
            disabled={loading}
            onClick={onGoogle}
            style={{ marginTop: 4 }}
          >
            Continue with Google
          </button>

          <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>
            Accounts and passwords are managed in Firebase Authentication. Make sure this user exists there.
          </div>
        </form>
      </div>
    </div>
  );
}

