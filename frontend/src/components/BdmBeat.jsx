// Today's Beat list with filter tabs and search, plus the Skip Today panel.
import { useMemo, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Search } from "lucide-react";
import { Chip, EmptyState, SectionTitle, StatusPill, formatInr } from "./ui.jsx";

const FILTERS = ["All", "Declining", "Quiet", "Active", "Never Billed"];
const BEAT_LIMIT = 10;
const SEARCH_LIMIT = 40;

export function isSkippable(outlet) {
  return (
    outlet.segment === "Active" &&
    outlet.days_since_visit !== null &&
    outlet.days_since_visit <= 14
  );
}

function primaryReason(outlet) {
  const first = outlet.reasons[0] || "";
  return first.replace(" vs prior 4 months", " vs avg");
}

function recencyReason(outlet) {
  return (
    outlet.reasons.find(
      (text) => text.startsWith("Not visited") || text.startsWith("Visited") ||
        text.startsWith("No visit")
    ) || null
  );
}

function OutletCard({ outlet, onOpen }) {
  const recency = recencyReason(outlet);
  return (
    <button
      type="button"
      onClick={() => onOpen(outlet.outlet_id)}
      className="w-full rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm transition hover:border-slate-300 hover:shadow"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold text-slate-900">
              {outlet.name}
            </span>
            {outlet.visited_today && (
              <CheckCircle2
                className="h-4 w-4 shrink-0 text-emerald-600"
                aria-label="Visited today"
              />
            )}
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            {outlet.outlet_id} &middot; {outlet.town}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <StatusPill value={outlet.segment} />
          <ChevronRight className="h-4 w-4 text-slate-300" />
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <Chip>{primaryReason(outlet)}</Chip>
        {recency && <Chip>{recency}</Chip>}
        {outlet.cluster_id && <Chip tone="outline">Cluster</Chip>}
        {!outlet.has_coords && <Chip tone="outline">No GPS</Chip>}
      </div>
      <p className="mt-3 text-xs text-slate-400">
        Last month {formatInr(outlet.last_month_billing)}
      </p>
    </button>
  );
}

export default function BdmBeat({ outlets, onOpenOutlet }) {
  const [filter, setFilter] = useState("All");
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();

  const pool = useMemo(
    () => (needle ? outlets : outlets.filter((o) => !isSkippable(o))),
    [outlets, needle]
  );

  const counts = useMemo(() => {
    const result = { All: pool.length };
    pool.forEach((o) => {
      result[o.segment] = (result[o.segment] || 0) + 1;
    });
    return result;
  }, [pool]);

  const matches = useMemo(
    () =>
      pool.filter((o) => {
        const segmentOk = filter === "All" || o.segment === filter;
        const textOk =
          !needle ||
          o.name.toLowerCase().includes(needle) ||
          o.outlet_id.toLowerCase().includes(needle);
        return segmentOk && textOk;
      }),
    [pool, filter, needle]
  );

  const focused = filter === "All" && !needle;
  const limit = focused ? BEAT_LIMIT : SEARCH_LIMIT;
  const shown = matches.slice(0, limit);

  return (
    <section aria-label="Today's Beat">
      <SectionTitle
        right={
          <span className="text-xs text-slate-500">
            {focused ? "Top " + shown.length + " by priority" : matches.length + " found"}
          </span>
        }
      >
        Today's Beat
      </SectionTitle>

      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search outlet name or code"
          aria-label="Search outlets"
          className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-slate-400 focus:ring-2 focus:ring-slate-100"
        />
      </div>

      <div className="-mx-4 mt-3 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0">
        {FILTERS.map((name) => (
          <button
            key={name}
            type="button"
            onClick={() => setFilter(name)}
            className={
              "whitespace-nowrap rounded-full border px-3 py-1.5 text-sm " +
              (filter === name
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50")
            }
          >
            {name} <span className="opacity-60">{counts[name] || 0}</span>
          </button>
        ))}
      </div>

      <ul className="mt-4 space-y-3">
        {shown.map((outlet) => (
          <li key={outlet.outlet_id}>
            <OutletCard outlet={outlet} onOpen={onOpenOutlet} />
          </li>
        ))}
      </ul>
      {shown.length === 0 && (
        <EmptyState
          title="No outlets match"
          hint="Try another tab or clear the search."
          icon={Search}
        />
      )}
      {matches.length > shown.length && (
        <p className="mt-3 text-center text-xs text-slate-400">
          Showing {shown.length} of {matches.length}. Use a tab or search to
          see the rest.
        </p>
      )}
    </section>
  );
}

export function SkipToday({ outlets, onOpenOutlet }) {
  const [open, setOpen] = useState(false);
  const skipped = outlets.filter(isSkippable);
  return (
    <section aria-label="Skip Today">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 text-left shadow-sm"
      >
        <span>
          <span className="text-sm font-semibold text-slate-900">
            Skip Today
          </span>
          <span className="ml-2 text-xs text-slate-500">
            {skipped.length} healthy outlets visited in the last 2 weeks
          </span>
        </span>
        <ChevronDown
          className={"h-4 w-4 text-slate-400 transition " + (open ? "rotate-180" : "")}
        />
      </button>
      {open && (
        <ul className="mt-2 divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {skipped.length === 0 && (
            <li className="px-4 py-4 text-sm text-slate-500">
              Nothing to skip right now.
            </li>
          )}
          {skipped.slice(0, 30).map((outlet) => (
            <li key={outlet.outlet_id}>
              <button
                type="button"
                onClick={() => onOpenOutlet(outlet.outlet_id)}
                className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-slate-50"
              >
                <span className="min-w-0">
                  <span className="block truncate text-sm text-slate-800">
                    {outlet.name}
                  </span>
                  <span className="text-xs text-slate-500">
                    {outlet.outlet_id} &middot; {outlet.town}
                  </span>
                </span>
                <span className="shrink-0 text-xs text-slate-500">
                  {outlet.days_since_visit === 0
                    ? "Today"
                    : outlet.days_since_visit + "d ago"}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
