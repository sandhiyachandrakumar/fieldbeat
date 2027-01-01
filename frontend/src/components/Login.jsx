// Sign-in page used by two separate routes: BDM portal (/) and Management portal (/manager).
import { useEffect, useState } from "react";
import { Eye, EyeOff, KeyRound, LayoutDashboard, Route } from "lucide-react";
import { getJson, postJson } from "../api.js";
import { clearNotice, peekNotice, setAuth } from "../auth.js";

const PORTALS = {
  bdm: {
    icon: Route,
    heading: "Field sign in",
    blurb: "For Business Development Managers. See today's beat and log visits.",
    idLabel: "BDM ID",
    idPlaceholder: "For example BDM005",
    otherLabel: "Management sign in",
    otherPath: "/manager",
  },
  manager: {
    icon: LayoutDashboard,
    heading: "Management sign in",
    blurb: "For leadership. Coverage, billing health and flagged visits.",
    idLabel: "Username",
    idPlaceholder: "manager",
    otherLabel: "BDM sign in",
    otherPath: "/",
  },
};

function DemoCredentials({ portal, onPick }) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getJson("/api/auth/demo-credentials")
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  if (failed) {
    return <p className="text-xs text-slate-500">Demo credentials are switched off.</p>;
  }
  if (!data) {
    return <p className="text-xs text-slate-500">Loading</p>;
  }
  const rows =
    portal === "manager"
      ? [{ ...data.manager, name: "Management", territory: "All territories" }]
      : data.bdms;
  return (
    <ul className="max-h-56 divide-y divide-slate-100 overflow-y-auto text-sm">
      {rows.map((row) => (
        <li key={row.username}>
          <button
            type="button"
            onClick={() => onPick(row.username, row.password)}
            className="flex w-full items-center justify-between gap-3 px-1 py-2 text-left hover:bg-slate-50"
          >
            <span className="min-w-0">
              <span className="block truncate font-medium text-slate-800">
                {row.name}
              </span>
              <span className="block text-xs text-slate-500">
                {row.territory}
              </span>
            </span>
            <span className="shrink-0 text-right text-xs text-slate-500">
              <span className="block">{row.username}</span>
              <span className="block">{row.password}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function Login({ portal, go }) {
  const config = PORTALS[portal];
  const Icon = config.icon;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(() => peekNotice());
  const [busy, setBusy] = useState(false);
  const [showDemo, setShowDemo] = useState(false);

  useEffect(() => {
    setNotice(peekNotice());
    setUsername("");
    setPassword("");
    setError(null);
  }, [portal]);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session = await postJson("/api/auth/login", {
        portal,
        username,
        password,
      });
      clearNotice();
      setAuth(portal, session);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const link = (path, label) => (
    <a
      href={path}
      onClick={(event) => {
        event.preventDefault();
        go(path);
      }}
      className="font-medium text-slate-700 underline underline-offset-2"
    >
      {label}
    </a>
  );

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm space-y-5">
        <div className="text-center">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-slate-900 text-white">
            <Icon className="h-5 w-5" />
          </div>
          <p className="text-sm font-medium text-slate-500">FieldBeat</p>
          <h1 className="text-xl font-semibold text-slate-900">
            {config.heading}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{config.blurb}</p>
        </div>

        <form
          onSubmit={submit}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
        >
          {notice && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              {notice}
            </div>
          )}
          <label className="block text-sm font-medium text-slate-700">
            {config.idLabel}
            <input
              type="text"
              autoComplete="username"
              autoCapitalize="characters"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              placeholder={config.idPlaceholder}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
              required
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Password
            <div className="relative mt-1">
              <input
                type={show ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-lg border border-slate-300 py-2 pl-3 pr-10 text-sm font-normal outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
                required
              />
              <button
                type="button"
                onClick={() => setShow((value) => !value)}
                className="absolute right-2 top-2 text-slate-400 hover:text-slate-600"
                aria-label={show ? "Hide password" : "Show password"}
              >
                {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </label>
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </div>
          )}
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {busy ? "Signing in" : "Sign in"}
          </button>
        </form>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <button
            type="button"
            onClick={() => setShowDemo((value) => !value)}
            className="flex w-full items-center gap-2 text-sm font-medium text-slate-700"
          >
            <KeyRound className="h-4 w-4 text-slate-400" />
            Demo credentials
            <span className="ml-auto text-xs font-normal text-slate-400">
              {showDemo ? "Hide" : "Show"}
            </span>
          </button>
          {showDemo && (
            <div className="mt-3">
              <p className="mb-2 text-xs text-slate-500">
                Shown for reviewers only. Select a row to fill the form.
              </p>
              <DemoCredentials
                portal={portal}
                onPick={(user, pass) => {
                  setUsername(user);
                  setPassword(pass);
                }}
              />
            </div>
          )}
        </div>

        <p className="text-center text-sm text-slate-500">
          {link(config.otherPath, config.otherLabel)}
          <span className="mx-2 text-slate-300">|</span>
          {link("/owner-inbox", "Owner phone (demo)")}
        </p>
      </div>
    </div>
  );
}
