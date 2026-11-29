// Admin screens (/admin/...) - owned by the admin lanes. Add { path, render } entries here;
// src/router.tsx collects them. Authorisation is the server's (the /api/admin router); hiding a screen
// here is convenience, never the control.
import { useEffect, useState, type ReactNode } from "react";
import type { AppRoute } from "../../router";
import { Link } from "../../router";
import "./admin.css";
import { AccessScreen } from "./AccessScreen";
import { CategoriesScreen } from "./CategoriesScreen";
import { FilmEditor } from "./FilmEditor";
import { FilmsScreen } from "./FilmsScreen";
import { HallsScreen } from "./HallsScreen";
import { ListsScreen } from "./ListsScreen";
import { ManagersScreen } from "./ManagersScreen";
import { ShowtimesScreen } from "./ShowtimesScreen";
import { VenueScreen } from "./VenueScreen";

/** Every /admin screen: a manager or customer who opens one (by typing the address) is told so, as on the change log,
 *  instead of being shown admin menus whose every request the server would refuse (owner walk 2026-11-30). */
function AdminOnly({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    fetch("/api/auth/me", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then((b) => live && setRole(b ? String(b.role) : null), () => live && setRole(null));
    return () => {
      live = false;
    };
  }, []);
  if (role === undefined) return null;
  if (role === "admin") return <>{children}</>;
  return <section className="admin"><p>This page is for administrators.</p></section>;
}

function AdminHome() {
  return (
    <section className="admin">
      <h1>Administration</h1>
      <ul className="admin-list">
        <li><Link to="/admin/movies">Films</Link></li>
        <li><Link to="/admin/lookups">Lists</Link></li>
        <li><Link to="/admin/venue">Venue</Link></li>
        <li><Link to="/admin/halls">Halls</Link></li>
        <li><Link to="/admin/seat-categories">Seat categories and pricing</Link></li>
        <li><Link to="/admin/showtimes">Showtimes</Link></li>
        <li><Link to="/admin/managers">Manager accounts</Link></li>
        <li><Link to="/admin/access">Admin access</Link></li>
      </ul>
    </section>
  );
}

export const adminRoutes: AppRoute[] = [
  { path: "/admin", render: () => <AdminOnly><AdminHome /></AdminOnly> },
  { path: "/admin/movies", render: () => <AdminOnly><FilmsScreen /></AdminOnly> },
  // "new" is matched first: /admin/movies/:movieId would otherwise take it as an id.
  { path: "/admin/movies/new", render: () => <AdminOnly><FilmEditor key="new" /></AdminOnly> },
  { path: "/admin/movies/:movieId", render: (p) => <AdminOnly><FilmEditor key={p.movieId} movieId={p.movieId} /></AdminOnly> },
  { path: "/admin/lookups", render: () => <AdminOnly><ListsScreen /></AdminOnly> },
  { path: "/admin/venue", render: () => <AdminOnly><VenueScreen /></AdminOnly> },
  { path: "/admin/halls", render: () => <AdminOnly><HallsScreen /></AdminOnly> },
  { path: "/admin/seat-categories", render: () => <AdminOnly><CategoriesScreen /></AdminOnly> },
  { path: "/admin/showtimes", render: () => <AdminOnly><ShowtimesScreen /></AdminOnly> },
  { path: "/admin/managers", render: () => <AdminOnly><ManagersScreen /></AdminOnly> },
  { path: "/admin/access", render: () => <AdminOnly><AccessScreen /></AdminOnly> },
];
