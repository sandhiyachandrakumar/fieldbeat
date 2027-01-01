// App shell: path routing (/ BDM portal, /manager portal, /owner-inbox) and sign-out.
import { useCallback, useEffect, useState } from "react";
import { LogOut } from "lucide-react";
import BdmHome from "./components/BdmHome.jsx";
import Login from "./components/Login.jsx";
import Management from "./components/Management.jsx";
import MockInbox from "./components/MockInbox.jsx";
import OwnerConfirm from "./components/OwnerConfirm.jsx";
import RevenueAtRisk from "./components/RevenueAtRisk.jsx";
import VisitDrawer from "./components/VisitDrawer.jsx";
import { clearAuth, getAuth, onAuthChange } from "./auth.js";

function usePath() {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const handler = () => setPath(window.location.pathname);
    window.addEventListener("popstate", handler);
    return () => window.removeEventListener("popstate", handler);
  }, []);
  const go = useCallback((next) => {
    window.history.pushState({}, "", next);
    setPath(next);
  }, []);
  return [path, go];
}

function useAuthVersion() {
  const [version, setVersion] = useState(0);
  useEffect(() => onAuthChange(() => setVersion((v) => v + 1)), []);
  return version;
}

function Header({ title, user, subtitle, onSignOut, children }) {
  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-3">
        <span className="text-lg font-semibold tracking-tight text-slate-900">
          FieldBeat
        </span>
        <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
          {title}
        </span>
        <div className="ml-auto flex items-center gap-3">
          {children}
          {user && (
            <div className="hidden text-right leading-tight sm:block">
              <p className="text-sm font-medium text-slate-800">{user}</p>
              {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
            </div>
          )}
          {onSignOut && (
            <button
              type="button"
              onClick={onSignOut}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

function BdmApp({ session, go }) {
  const [outletId, setOutletId] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const signOut = () => {
    clearAuth("bdm");
    go("/");
  };
  return (
    <>
      <BdmHome
        session={session}
        refreshKey={refreshKey}
        onOpenOutlet={setOutletId}
        onSignOut={signOut}
      />
      {outletId && (
        <VisitDrawer
          outletId={outletId}
          bdmId={session.bdm_id}
          onClose={() => setOutletId(null)}
          onLogged={() => setRefreshKey((value) => value + 1)}
        />
      )}
    </>
  );
}

function ManagerApp({ session, go, path }) {
  const onRisk = path.startsWith("/manager/risk");
  const signOut = () => {
    clearAuth("manager");
    go("/manager");
  };
  const tab = (target, label, active) => (
    <a
      href={target}
      onClick={(event) => {
        event.preventDefault();
        go(target);
      }}
      className={
        "border-b-2 px-1 pb-3 text-sm font-medium " +
        (active
          ? "border-slate-900 text-slate-900"
          : "border-transparent text-slate-500 hover:text-slate-800")
      }
    >
      {label}
    </a>
  );
  return (
    <div className="min-h-screen bg-slate-50">
      <Header
        title="Management"
        user={session.name}
        subtitle="All territories"
        onSignOut={signOut}
      />
      <nav className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl gap-6 px-4 pt-3 sm:px-6">
          {tab("/manager", "Overview", !onRisk)}
          {tab("/manager/risk", "Revenue at risk", onRisk)}
        </div>
      </nav>
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        {onRisk ? <RevenueAtRisk /> : <Management refreshKey={0} />}
      </main>
    </div>
  );
}

function OwnerPhone({ go }) {
  return (
    <div className="min-h-screen bg-slate-50">
      <Header title="Owner phone (demo)">
        <a
          href="/"
          onClick={(event) => {
            event.preventDefault();
            go("/");
          }}
          className="text-sm text-slate-600 underline underline-offset-2"
        >
          Back to sign in
        </a>
      </Header>
      <main className="mx-auto max-w-2xl px-4 py-6">
        <MockInbox refreshKey={0} onAnswered={() => {}} />
      </main>
    </div>
  );
}

export default function App() {
  const [path, go] = usePath();
  useAuthVersion();

  if (path.startsWith("/confirm/")) {
    return <OwnerConfirm token={path.split("/")[2]} />;
  }
  if (path.startsWith("/owner-inbox")) {
    return <OwnerPhone go={go} />;
  }
  if (path.startsWith("/manager")) {
    const session = getAuth("manager");
    return session ? (
      <ManagerApp session={session} go={go} path={path} />
    ) : (
      <Login portal="manager" go={go} />
    );
  }
  const session = getAuth("bdm");
  return session ? (
    <BdmApp session={session} go={go} />
  ) : (
    <Login portal="bdm" go={go} />
  );
}
