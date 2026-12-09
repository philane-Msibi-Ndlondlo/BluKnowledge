import { SignOutButton } from "@clerk/nextjs";

export default function UnauthorizedPage() {
  return <main className="auth-page"><section className="panel auth-denied"><span className="brand__mark">BK</span><h1>Workspace access denied</h1><p>Your session is valid, but it is not an active membership in the configured Blu I Tech organisation. Ask an administrator for an invitation or switch organisations.</p><SignOutButton><button className="button button--primary" type="button">Sign out</button></SignOutButton></section></main>;
}
