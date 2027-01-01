// BDM homepage: personal header, week stats, today's beat, recent visits.
import { useCallback, useEffect, useState } from "react";
import { Check, ExternalLink, LogOut } from "lucide-react";
import { getJson, postJson } from "../api.js";
import BdmBeat, { SkipToday } from "./BdmBeat.jsx";
import {
  Chip, EmptyState, ErrorNote, SectionTitle, Skeleton, SkeletonCards,
  StatCard, StatusPill,
} from "./ui.jsx";

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function prettyDate(iso) {
  if (!iso) {
    return "";
  }
  const [year, month, day] = iso.split("-");
  return Number(day) + " " + MONTHS[Number(month) - 1] + " " + year;
}

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) {
    return "Good morning";
  }
  return hour < 17 ? "Good afternoon" : "Good evening";
}

function FollowUps({ items, onDone, busyId }) {
  if (items.length === 0) {
    return (
      <EmptyState
        title="No open follow-ups"
        hint="Actions you agree on during visits will show up here."
        icon={Check}
      />
    );
  }
  return (
    <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
      {items.map((item) => (
        <li
          key={item.visit_id}
          className="flex items-center justify-between gap-3 px-4 py-3"
        >
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-slate-800">
              {item.text}
            </p>
            <p className="text-xs text-slate-500">
              {item.outlet_name} &middot; visited {prettyDate(item.visit_date)}
              {item.due ? " \u00B7 due " + prettyDate(item.due) : ""}
            </p>
          </div>
          <button
            type="button"
            disabled={busyId === item.visit_id}
            onClick={() => onDone(item.visit_id)}
            className="shrink-0 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Mark done
          </button>
        </li>
      ))}
    </ul>
  );
}

function RecentVisits({ visits, onOpenOutlet }) {
  return (
    <section aria-label="Recent Visits">
      <SectionTitle>Recent Visits</SectionTitle>
      {visits.length === 0 ? (
        <EmptyState title="No visits logged yet" />
      ) : (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {visits.map((visit) => (
            <li key={visit.visit_id}>
              <button
                type="button"
                onClick={() => onOpenOutlet(visit.outlet_id)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-50"
              >
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium text-slate-800">
                    {visit.outlet_name}
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5">
                    <span className="text-xs text-slate-500">
                      {prettyDate(visit.visit_date)}
                    </span>
                    <Chip>{visit.reason}</Chip>
                  </span>
                </span>
                <StatusPill value={visit.trust_score} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function BdmHome({
  session, refreshKey, onOpenOutlet, onSignOut,
}) {
  const bdmId = session.bdm_id;
  const [home, setHome] = useState(null);
  const [beat, setBeat] = useState(null);
  const [error, setError] = useState(null);
  const [showFollowups, setShowFollowups] = useState(false);
  const [busyId, setBusyId] = useState(null);

  const load = useCallback(() => {
    return Promise.all([
      getJson("/api/bdms/" + bdmId + "/home"),
      getJson("/api/bdms/" + bdmId + "/beat"),
    ])
      .then(([homeData, beatData]) => {
        setHome(homeData);
        setBeat(beatData);
        setError(null);
      })
      .catch((err) => setError(err.message));
  }, [bdmId]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const markDone = async (visitId) => {
    setBusyId(visitId);
    try {
      await postJson("/api/followups/" + visitId + "/done");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  };

  const stats = home ? home.stats : null;
  const territory = home ? home.bdm.territory : "";
  const firstName = session.name.split(" ")[0];

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-3xl items-start justify-between gap-4 px-4 py-5">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
              FieldBeat
            </p>
            <h1 className="mt-1 text-xl font-semibold tracking-tight text-slate-900">
              {greeting()}, {firstName}
            </h1>
            <p className="mt-0.5 text-sm text-slate-500">
              {bdmId}
              {territory ? " \u00B7 " + territory : ""}
              {" \u00B7 "}
              {prettyDate(home ? home.today : "2026-07-31")}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <a
              href="/owner-inbox"
              target="_blank"
              rel="noreferrer"
              className="hidden items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-slate-500 hover:text-slate-900 sm:flex"
            >
              <ExternalLink className="h-4 w-4" />
              Owner phone
            </a>
            <button
              type="button"
              onClick={onSignOut}
              aria-label="Sign out"
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
            >
              <LogOut className="h-4 w-4" />
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-8 px-4 py-6">
        {error && <ErrorNote>{error}</ErrorNote>}

        <section aria-label="My Day and Week">
          <SectionTitle>My Day &amp; Week</SectionTitle>
          {!stats ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-24" />
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <StatCard
                label="Priority Coverage"
                value={stats.priority_covered + "/" + stats.priority_total}
                hint="visited this week"
              />
              <StatCard
                label="Open Follow-ups"
                value={stats.open_followups}
                hint={showFollowups ? "tap to hide" : "tap to view"}
                active={showFollowups}
                onClick={() => setShowFollowups((value) => !value)}
              />
              <StatCard
                label="Awaiting Owner"
                value={stats.awaiting_confirmation}
                hint="confirmations pending"
              />
              <StatCard
                label="Visits Today"
                value={stats.visits_today}
                hint={stats.visits_today_app + " logged in app"}
              />
            </div>
          )}
          {stats && showFollowups && (
            <div className="mt-3">
              <FollowUps
                items={home.followups}
                onDone={markDone}
                busyId={busyId}
              />
            </div>
          )}
        </section>

        {!beat ? (
          <SkeletonCards count={4} />
        ) : (
          <BdmBeat outlets={beat.outlets} onOpenOutlet={onOpenOutlet} />
        )}

        {home && (
          <RecentVisits
            visits={home.recent_visits}
            onOpenOutlet={onOpenOutlet}
          />
        )}

        {beat && (
          <SkipToday outlets={beat.outlets} onOpenOutlet={onOpenOutlet} />
        )}
      </main>
    </div>
  );
}
