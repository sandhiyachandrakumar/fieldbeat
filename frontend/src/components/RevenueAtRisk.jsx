// Manager view: revenue at risk by BDM and outlet, plus a recovery simulator.
import { useEffect, useMemo, useState } from "react";
import { RotateCcw, TrendingDown } from "lucide-react";
import { getJson } from "../api.js";
import {
  DEFAULT_ASSUMPTIONS, STRATEGIES, sensitivity, simulate,
} from "../simulate.js";
import {
  Chip, EmptyState, ErrorNote, Skeleton, StatCard, StatusPill, formatInr,
} from "./ui.jsx";

function Slider({ label, value, min, max, step = 1, onChange, format }) {
  return (
    <label className="block">
      <span className="flex items-center justify-between text-sm text-slate-700">
        {label}
        <span className="font-medium tabular-nums text-slate-900">
          {format ? format(value) : value}
        </span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="mt-1 w-full accent-slate-800"
      />
    </label>
  );
}

function CapacityChart({ points, current }) {
  const width = 720;
  const height = 190;
  const pad = 28;
  const maxY = Math.max(...points.map((p) => p.recovered), 1);
  const maxX = points[points.length - 1].capacity || 1;
  const x = (value) => pad + (value / maxX) * (width - pad - 8);
  const y = (value) => height - pad - (value / maxY) * (height - pad - 10);
  const line = points
    .map((p) => x(p.capacity).toFixed(1) + "," + y(p.recovered).toFixed(1))
    .join(" ");
  return (
    <svg
      viewBox={"0 0 " + width + " " + height}
      className="h-auto w-full"
      role="img"
      aria-label="Recovered revenue by weekly visit capacity"
    >
      <line x1={pad} y1={height - pad} x2={width - 8} y2={height - pad} stroke="#e2e8f0" />
      <line x1={pad} y1={10} x2={pad} y2={height - pad} stroke="#e2e8f0" />
      <polyline points={line} fill="none" stroke="#475569" strokeWidth="2" />
      <line
        x1={x(current)}
        y1={10}
        x2={x(current)}
        y2={height - pad}
        stroke="#0f172a"
        strokeDasharray="3 3"
      />
      <text x={pad} y={height - 8} fontSize="11" fill="#94a3b8">0</text>
      <text x={width - 64} y={height - 8} fontSize="11" fill="#94a3b8">
        {maxX} visits
      </text>
      <text x={pad + 4} y={18} fontSize="11" fill="#94a3b8">
        {formatInr(maxY)} a month
      </text>
    </svg>
  );
}

function Simulator({ data }) {
  const initial = useMemo(
    () => ({
      ...DEFAULT_ASSUMPTIONS,
      recovery: { ...data.defaults.recovery_rate },
      visitsNeeded: { ...data.defaults.visits_needed },
      capacity: data.defaults.capacity_per_week,
      weeks: data.defaults.weeks,
    }),
    [data]
  );
  const [a, setA] = useState(initial);
  const result = useMemo(() => simulate(data.outlets, a), [data, a]);
  const curve = useMemo(
    () => sensitivity(data.outlets, a, [0, 2, 4, 6, 8, 10, 12, 15, 20, 25, 30]),
    [data, a]
  );
  const totals = result.totals;
  const set = (patch) => setA((prev) => ({ ...prev, ...patch }));
  const pct = (value) => Math.round(value * 100) + "%";

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm" aria-label="Recovery simulator">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div>
          <h3 className="font-semibold text-slate-900">Recovery simulator</h3>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Each BDM spends a weekly visit budget on their at-risk outlets.
            Recovery rates and visits needed are assumptions you set, not
            measured from this data.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setA(initial)}
          className="flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
        >
          <RotateCcw className="h-4 w-4" />
          Reset
        </button>
      </div>

      <div className="grid gap-6 p-5 lg:grid-cols-[18rem_1fr]">
        <div className="space-y-4">
          <Slider
            label="Visits per BDM per week"
            value={a.capacity}
            min={0}
            max={30}
            onChange={(capacity) => set({ capacity })}
          />
          <Slider
            label="Weeks"
            value={a.weeks}
            min={1}
            max={26}
            onChange={(weeks) => set({ weeks })}
          />
          <Slider
            label="Recovery rate, Declining"
            value={a.recovery.Declining}
            min={0}
            max={1}
            step={0.05}
            format={pct}
            onChange={(v) => set({ recovery: { ...a.recovery, Declining: v } })}
          />
          <Slider
            label="Recovery rate, Quiet"
            value={a.recovery.Quiet}
            min={0}
            max={1}
            step={0.05}
            format={pct}
            onChange={(v) => set({ recovery: { ...a.recovery, Quiet: v } })}
          />
          <Slider
            label="Visits to win back, Declining"
            value={a.visitsNeeded.Declining}
            min={1}
            max={6}
            onChange={(v) =>
              set({ visitsNeeded: { ...a.visitsNeeded, Declining: v } })
            }
          />
          <Slider
            label="Visits to win back, Quiet"
            value={a.visitsNeeded.Quiet}
            min={1}
            max={6}
            onChange={(v) =>
              set({ visitsNeeded: { ...a.visitsNeeded, Quiet: v } })
            }
          />
          <label className="block text-sm text-slate-700">
            Who to visit first
            <select
              value={a.strategy}
              onChange={(event) => set({ strategy: event.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {Object.entries(STRATEGIES).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard
              label="Expected recovery"
              value={formatInr(totals.recovered)}
              hint={"a month, " + pct(totals.share) + " of at risk"}
            />
            <StatCard
              label="Annualised"
              value={formatInr(totals.recovered * 12)}
              hint="if the monthly gain holds"
            />
            <StatCard
              label="Outlets covered"
              value={totals.covered + "/" + totals.total}
              hint={totals.visitsUsed + " of " + totals.visitsNeeded + " visits"}
            />
          </div>

          <div>
            <h4 className="mb-2 text-sm font-semibold text-slate-900">
              By BDM
            </h4>
            <ul className="space-y-2">
              {result.perBdm.map((g) => (
                <li key={g.bdm_id}>
                  <div className="flex items-center justify-between text-xs text-slate-600">
                    <span>{g.name}</span>
                    <span className="tabular-nums">
                      {formatInr(g.recovered)} of {formatInr(g.atRisk)}
                      {" \u00B7 "}
                      {g.covered}/{g.total} outlets
                    </span>
                  </div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100">
                    <div
                      className="h-2 rounded-full bg-slate-800"
                      style={{
                        width: (g.atRisk ? (g.recovered / g.atRisk) * 100 : 0) + "%",
                      }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h4 className="text-sm font-semibold text-slate-900">
              What more visit capacity buys
            </h4>
            <p className="mb-1 text-xs text-slate-500">
              Expected monthly recovery as weekly visits per BDM rise. The
              dashed line is your current setting.
            </p>
            <CapacityChart points={curve} current={Math.min(a.capacity, 30)} />
          </div>
        </div>
      </div>
    </section>
  );
}

export default function RevenueAtRisk() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    getJson("/api/manager/revenue-at-risk")
      .then(setData)
      .catch((err) => setError(err.message));
  }, []);

  if (error) {
    return <ErrorNote>{error}</ErrorNote>;
  }
  if (!data) {
    return (
      <div className="space-y-6" role="status" aria-label="Loading revenue at risk">
        <div className="grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-72" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  const { totals, by_segment: seg, by_bdm: bdms } = data;
  const topBdm = Math.max(...bdms.map((b) => b.monthly), 1);

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-xl tracking-tight font-semibold text-slate-900">
          Revenue at risk
        </h2>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">
          Monthly billing slipping away from Declining and Quiet outlets: the
          earlier baseline minus the last 2 months. Declining uses the prior
          4 month average. Quiet uses the average of the months it billed.
          This is gross slippage from these outlets. Other outlets may be
          offsetting it, so it is not the net change in company billing.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="At risk every month"
          value={formatInr(totals.monthly)}
          hint={
            totals.outlets + " outlets, " +
            Math.round((totals.monthly / data.context.billing_last_month) * 100) +
            "% of July billing"
          }
        />
        <StatCard
          label="Annualised"
          value={formatInr(totals.annual)}
          hint="if nothing changes"
        />
        <StatCard
          label="Declining vs Quiet"
          value={
            formatInr((seg.Declining || { monthly: 0 }).monthly) +
            " / " +
            formatInr((seg.Quiet || { monthly: 0 }).monthly)
          }
          hint={
            (seg.Declining || { outlets: 0 }).outlets + " declining, " +
            (seg.Quiet || { outlets: 0 }).outlets + " quiet"
          }
        />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900">By BDM</h3>
            <p className="text-sm text-slate-500">
              Where the at-risk revenue sits, and how many of those outlets
              have had no visit in 30 days.
            </p>
          </div>
          <ul className="divide-y divide-slate-100">
            {bdms.map((b) => (
              <li key={b.bdm_id} className="p-4">
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span className="font-medium text-slate-900">
                    {b.name}
                    <span className="font-normal text-slate-500">
                      {" "}{b.territory}
                    </span>
                  </span>
                  <span className="tabular-nums text-slate-700">
                    {formatInr(b.monthly)}
                  </span>
                </div>
                <div className="mt-2 h-2 rounded-full bg-slate-100">
                  <div
                    className="h-2 rounded-full bg-slate-500"
                    style={{ width: (b.monthly / topBdm) * 100 + "%" }}
                  />
                </div>
                <p className="mt-1.5 text-xs text-slate-500">
                  {b.outlets} outlets, {b.unvisited_30d} unvisited for 30+ days
                </p>
              </li>
            ))}
            {bdms.length === 0 && (
              <li className="p-4">
                <EmptyState title="Nothing at risk" icon={TrendingDown} />
              </li>
            )}
          </ul>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900">Biggest outlets at risk</h3>
            <p className="text-sm text-slate-500">Top 10 by monthly revenue slipping.</p>
          </div>
          <ul className="divide-y divide-slate-100">
            {data.outlets.slice(0, 10).map((o) => (
              <li key={o.outlet_id} className="flex items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-900">{o.name}</p>
                  <p className="text-xs text-slate-500">
                    {o.bdm_name}, {o.town}
                    {" \u00B7 "}
                    {o.days_since_visit === null
                      ? "no visit in window"
                      : "visited " + o.days_since_visit + "d ago"}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-sm tabular-nums text-slate-700">
                    {formatInr(o.at_risk)}
                  </span>
                  <StatusPill value={o.segment} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <Simulator data={data} />

      <p className="text-xs text-slate-400">
        <Chip tone="outline">Scenario tool</Chip> Results are estimates from
        the assumptions above, not a forecast.
      </p>
    </div>
  );
}
