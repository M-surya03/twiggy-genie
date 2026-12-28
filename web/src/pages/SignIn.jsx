import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useSession } from "../state/session";

export default function SignIn() {
  const { token, signIn } = useSession();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (token) return <Navigate to="/" replace />;

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const result = await api("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      signIn(result.access_token, result.user);
      navigate("/", { replace: true });
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-page__top">
        <span className="auth-page__brand">T</span>
        <div>
          <strong>twiggy</strong>
          <span>Food that understands you</span>
        </div>
      </div>
      <section className="auth-page__content">
        <div className="auth-page__intro">
          <p>Welcome back</p>
          <h2>Find dinner without the scroll.</h2>
        </div>
        <form className="auth-page__form" onSubmit={submit}>
          <h1>Sign in</h1>
          {error && <p role="alert" className="auth-page__error">{error}</p>}
          <label htmlFor="email">Email</label>
          <input id="email" name="email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required />
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" minLength={8} value={password} onChange={(event) => setPassword(event.target.value)} required />
          <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
      <div className="auth-page__bottom">
        <span>Personalised suggestions</span>
        <span>Profile-aware ordering</span>
        <span>Secure in-tab session</span>
      </div>
    </main>
  );
}
