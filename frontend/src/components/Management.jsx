// Desktop management dashboard: KPIs, coverage vs revenue, action queues.
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";
import { getJson } from "../api.js";
import {
  AuthImage, Chip, EmptyState, ErrorNote, Skeleton, StatusPill, formatInr,
} from "./ui.jsx";

function percent(value) {
  return (value * 100).toFixed(0) + "%";
}

function Kpi({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-2xl font-semibold tracking-tight text-slate-900">
        {value}
      </p>
      <p className="mt-1 text-sm text-slate-600">{label}</p>
      {hint && <p className="mt-0.5 text-xs text-slate-400">{hint}</p>}
    </div>
  );
}

function ShareBar({ value, tone }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-28 rounded-full bg-slate-100">
        <div
          className={"h-2 rounded-full " + tone}
          style={{ width: Math.min(100, value * 100) + "%" }}
        />
      </div>
      <span className="w-10 text-right text-sm tabular-nums text-slate-700">
        {percent(value)}
      </span>
    </div>
  );
}

export default function Management({ refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [photoOpen, setPhotoOpen] = useState(null);

  useEffect(() => {
    getJson("/api/manager/overview")
      .then(setData)
      .catch((err) => setError(err.message));
  }, [refreshKey]);

  if (error) {
    return <ErrorNote>{error}</ErrorNote>;
  }
  if (!data) {
    return (
      <div className="space-y-6" role="status" aria-label="Loading overview">
        <Skeleton className="h-12 w-64" />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <Skeleton key={idx} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-56" />
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Skeleton className="h-72" />
          <Skeleton className="h-72" />
        </div>
      </div>
    );
  }
  const kpis = data.kpis;

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-xl tracking-tight font-semibold text-slate-900">
          Territory overview
        </h2>
        <p className="text-sm text-slate-500">
          Demo date {data.today}. Visits are counted for May to July 2026.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label="Registered outlets" value={kpis.total_outlets} hint="After merging duplicate records" />
        <Kpi
          label="Billing in July"
          value={kpis.billing_last_month}
          hint={percent(kpis.active_billing_share) + " of all outlets"}
        />
        <Kpi label="Quiet high-value outlets" value={kpis.quiet_high_value} hint="No visit in 30+ days" />
        <Kpi label="Flagged visits" value={kpis.flagged_visits} hint="Low trust or denied by owner" />
        <Kpi label="Cross-territory visits" value={kpis.cross_territory_visits} hint="Soft flag, not rejected" />
        <Kpi label="Visits in window" value={kpis.visits_in_window.toLocaleString()} />
        <Kpi label="Outlets without location" value={kpis.outlets_without_coordinates} hint="Distance cannot be checked" />
        <Kpi label="50 m ambiguity clusters" value={kpis.clusters} />
      </div>

      <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 p-4">
          <h3 className="font-semibold text-slate-900">
            Visit coverage vs revenue share
          </h3>
          <p className="text-sm text-slate-500">
            Where field effort goes compared with where revenue comes from.
            Moving together is correlation, not proof that visits cause revenue.
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2 font-medium">Segment</th>
                <th className="px-4 py-2 font-medium">Outlets</th>
                <th className="px-4 py-2 font-medium">Visits</th>
                <th className="px-4 py-2 font-medium">Share of visits</th>
                <th className="px-4 py-2 font-medium">Share of revenue</th>
                <th className="px-4 py-2 font-medium">Visits per outlet</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.coverage.map((row) => (
                <tr key={row.segment}>
                  <td className="px-4 py-3">
                    <StatusPill value={row.segment} />
                  </td>
                  <td className="px-4 py-3 tabular-nums">{row.outlets}</td>
                  <td className="px-4 py-3 tabular-nums">{row.visits}</td>
                  <td className="px-4 py-3">
                    <ShareBar value={row.visit_share} tone="bg-slate-500" />
                  </td>
                  <td className="px-4 py-3">
                    <ShareBar value={row.revenue_share} tone="bg-emerald-600" />
                  </td>
                  <td className="px-4 py-3 tabular-nums">
                    {row.visits_per_outlet.toFixed(1)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900">
              Quiet high-value queue
            </h3>
            <p className="text-sm text-slate-500">
              High-value Declining or Quiet outlets with no visit in 30+ days.
            </p>
          </div>
          <ul className="divide-y divide-slate-100">
            {data.quiet_high_value.map((outlet) => (
              <li key={outlet.outlet_id} className="flex items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {outlet.name}
                  </p>
                  <p className="text-xs text-slate-500">
                    {outlet.bdm_name}, {outlet.town}, last visit{" "}
                    {outlet.days_since_visit === null
                      ? "not in window"
                      : outlet.days_since_visit + " days ago"}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-sm tabular-nums text-slate-600">
                    {formatInr(outlet.value_at_stake)} a month
                  </span>
                  <StatusPill value={outlet.segment} />
                </div>
              </li>
            ))}
            {data.quiet_high_value.length === 0 && (
              <li className="p-4">
                <EmptyState
                  icon={CheckCircle2}
                  title="Nothing waiting"
                  hint="Every high-value outlet was visited recently."
                />
              </li>
            )}
          </ul>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900">
              Flagged and low-trust visits
            </h3>
            <p className="text-sm text-slate-500">
              New app visits first, then the self-reported legacy log. Flags
              are prompts to ask, not verdicts.
            </p>
          </div>
          <ul className="max-h-[34rem] divide-y divide-slate-100 overflow-y-auto">
            {data.flagged.map((visit) => (
              <li key={visit.visit_id} className="space-y-2 p-4">
                <div className="flex items-center justify-between gap-3">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {visit.outlet_name}
                    <span className="font-normal text-slate-500">
                      {" "}
                      by {visit.bdm_name}
                    </span>
                  </p>
                  <div className="flex shrink-0 items-center gap-2">
                    <Chip>{visit.source === "live" ? "New app" : "Legacy log"}</Chip>
                    <StatusPill value={visit.trust_score} />
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {visit.location_source === "simulated" && (
                    <Chip tone="outline">Simulated location</Chip>
                  )}
                  {visit.source === "live" && !visit.photo_id && (
                    <Chip tone="outline">No photo</Chip>
                  )}
                </div>
                {visit.photo_id && (
                  <a
                    href="#photo"
                    onClick={(event) => {
                      event.preventDefault();
                      setPhotoOpen(visit.photo_id);
                    }}
                    aria-label="View storefront photo"
                  >
                    <AuthImage
                      photoId={visit.photo_id}
                      role="manager"
                      className="h-16 w-24 rounded-lg"
                      alt="Storefront"
                    />
                  </a>
                )}
                <ul className="space-y-0.5 text-xs text-slate-500">
                  {visit.reasons.slice(0, 4).map((reason) => (
                    <li key={reason[0]} className="flex items-start gap-1.5">
                      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-slate-400" />
                      {reason[0]}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
            {data.flagged.length === 0 && (
              <li className="p-4">
                <EmptyState
                  icon={ShieldCheck}
                  title="No flagged visits"
                  hint="Low-trust and denied visits will appear here."
                />
              </li>
            )}
          </ul>
        </section>
      </div>

      {photoOpen && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/70 p-4"
          onClick={() => setPhotoOpen(null)}
          role="dialog"
          aria-label="Storefront photo"
        >
          <AuthImage
            photoId={photoOpen}
            role="manager"
            className="max-h-[85vh] max-w-full rounded-xl"
            alt="Storefront"
          />
        </div>
      )}

      <details className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <summary className="cursor-pointer p-4 text-sm font-semibold text-slate-900">
          Data quality log ({data.data_quality.length} entries)
        </summary>
        <ul className="divide-y divide-slate-100 border-t border-slate-100 text-sm">
          {data.data_quality.map((item, idx) => (
            <li key={idx} className="px-4 py-2 text-slate-600">
              <span className="font-medium text-slate-800">
                {item.kind.replace(/_/g, " ")}
              </span>
              {" "}
              {item.ref}: {item.detail}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
