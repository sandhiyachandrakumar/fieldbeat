// Shared presentational pieces: pills, stat cards, skeletons, empty states.
import { useEffect, useState } from "react";
import { Image as ImageIcon, Inbox } from "lucide-react";
import { fetchBlobUrl } from "../api.js";

const PILL_STYLES = {
  Active: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Declining: "bg-orange-50 text-orange-700 ring-orange-200",
  Quiet: "bg-indigo-50 text-indigo-700 ring-indigo-200",
  "Never Billed": "bg-slate-100 text-slate-600 ring-slate-200",
  High: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Medium: "bg-amber-50 text-amber-700 ring-amber-200",
  Low: "bg-rose-50 text-rose-700 ring-rose-200",
  Denied: "bg-red-100 text-red-800 ring-red-300",
  Pending: "bg-slate-100 text-slate-600 ring-slate-200",
  Confirmed: "bg-emerald-50 text-emerald-700 ring-emerald-200",
};

export function StatusPill({ value }) {
  if (!value) {
    return null;
  }
  const style = PILL_STYLES[value] || PILL_STYLES.Pending;
  return (
    <span
      className={
        "inline-flex items-center whitespace-nowrap rounded-full px-2.5 " +
        "py-0.5 text-xs font-medium ring-1 ring-inset " +
        style
      }
    >
      {value}
    </span>
  );
}

export function Chip({ children, tone = "slate" }) {
  const tones = {
    slate: "bg-slate-100 text-slate-600",
    amber: "bg-amber-50 text-amber-700",
    outline: "border border-slate-200 bg-white text-slate-500",
  };
  return (
    <span
      className={
        "inline-flex items-center rounded-md px-2 py-0.5 text-xs " +
        tones[tone]
      }
    >
      {children}
    </span>
  );
}

export function formatInr(value) {
  const amount = Number(value || 0);
  if (amount >= 1e7) {
    return "\u20B9" + (amount / 1e7).toFixed(1) + " Cr";
  }
  if (amount >= 1e5) {
    return "\u20B9" + (amount / 1e5).toFixed(1) + " L";
  }
  if (amount >= 1e3) {
    return "\u20B9" + Math.round(amount / 1e3) + " K";
  }
  return "\u20B9" + Math.round(amount);
}

export function Skeleton({ className = "" }) {
  return (
    <div
      aria-hidden="true"
      className={"animate-pulse rounded-lg bg-slate-200/70 " + className}
    />
  );
}

export function SkeletonCards({ count = 4, height = "h-24" }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: count }).map((_, idx) => (
        <Skeleton key={idx} className={height} />
      ))}
    </div>
  );
}

export function EmptyState({ title, hint, icon: Icon = Inbox }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      <Icon className="mx-auto h-6 w-6 text-slate-300" />
      <p className="mt-3 text-sm font-medium text-slate-700">{title}</p>
      {hint && <p className="mt-1 text-sm text-slate-500">{hint}</p>}
    </div>
  );
}

export function ErrorNote({ children }) {
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
      {children}
    </div>
  );
}

export function StatCard({ label, value, hint, onClick, active }) {
  const body = (
    <>
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
        {label}
      </p>
      <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </>
  );
  const base = "rounded-xl border bg-white p-4 text-left shadow-sm ";
  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-expanded={active}
        className={
          base +
          "transition hover:border-slate-300 " +
          (active ? "border-slate-900" : "border-slate-200")
        }
      >
        {body}
      </button>
    );
  }
  return <div className={base + "border-slate-200"}>{body}</div>;
}

export function SectionTitle({ children, right }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-sm font-semibold text-slate-900">{children}</h2>
      {right}
    </div>
  );
}

// Loads a protected image with the signed-in role's token.
export function AuthImage({ photoId, role, className = "", alt = "Photo" }) {
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    let created = null;
    fetchBlobUrl("/api/photos/" + photoId, role)
      .then((value) => {
        created = value;
        if (live) {
          setUrl(value);
        }
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      if (created) {
        URL.revokeObjectURL(created);
      }
    };
  }, [photoId, role]);
  if (failed) {
    return (
      <div className={"flex items-center justify-center bg-slate-100 " + className}>
        <ImageIcon className="h-5 w-5 text-slate-300" />
      </div>
    );
  }
  if (!url) {
    return <Skeleton className={className} />;
  }
  return <img src={url} alt={alt} className={"object-cover " + className} />;
}
