import { Link } from "react-router-dom";

export default function NotFound() {
  return (
    <main className="page not-found">
      <p className="page__eyebrow">404</p>
      <h1>Page not found</h1>
      <p className="page__lede">This page does not exist or is no longer available.</p>
      <Link to="/">Back to Genie</Link>
    </main>
  );
}
