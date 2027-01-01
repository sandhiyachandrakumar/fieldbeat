// Mock owner inbox: generated confirmation messages with working Confirm/Deny buttons.
import { useCallback, useEffect, useState } from "react";
import { Ban, Check, MessageSquare, RefreshCw } from "lucide-react";
import { getJson, postJson } from "../api.js";
import { EmptyState, ErrorNote, SkeletonCards, StatusPill } from "./ui.jsx";

export default function MockInbox({ refreshKey, onAnswered }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = useCallback(() => {
    getJson("/api/confirmations")
      .then((rows) => {
        setItems(rows);
        setError(null);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const answer = async (token, confirmed) => {
    setBusy(token);
    try {
      await postJson("/api/confirmations/" + token, { confirmed });
      load();
      onAnswered();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">
            Mock owner inbox
          </h2>
          <p className="text-sm text-slate-500">
            Stand-in for the outlet owner's phone. A production build would
            send these through a WhatsApp or SMS gateway.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      {error && <ErrorNote>{error}</ErrorNote>}
      {!items && !error && <SkeletonCards count={2} height="h-36" />}
      {items && items.length === 0 && (
        <EmptyState
          icon={MessageSquare}
          title="No messages yet"
          hint="Log a shared-wall visit or a Low or Medium trust visit from the BDM homepage."
        />
      )}

      <ul className="space-y-3">
        {(items || []).map((item) => (
          <li
            key={item.token}
            className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <div className="flex items-center justify-between gap-3 text-xs text-slate-500">
              <span>
                To {item.owner_name || "Owner"}, {item.outlet_name},{" "}
                {item.phone || "no phone on file"}
              </span>
              <StatusPill value={item.status} />
            </div>
            <p className="rounded-2xl rounded-tl-sm bg-slate-100 p-3 text-sm text-slate-800">
              {item.message}
            </p>
            <p className="text-xs text-slate-500">
              Channel {item.channel || "mock"}
              {item.sent_to ? " to " + item.sent_to : ""}, delivery{" "}
              {(item.delivery_status || "mock").replace(/_/g, " ")}
              {item.delivery_error ? " (" + item.delivery_error + ")" : ""}.{" "}
              <a
                href={"/confirm/" + item.token}
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2"
              >
                Open the owner link
              </a>
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={item.status !== "Pending" || busy === item.token}
                onClick={() => answer(item.token, true)}
                className="flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Check className="h-4 w-4" />
                Confirm Visit
              </button>
              <button
                type="button"
                disabled={item.status !== "Pending" || busy === item.token}
                onClick={() => answer(item.token, false)}
                className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Ban className="h-4 w-4" />
                Deny Visit
              </button>
              <span className="ml-auto text-xs text-slate-400">
                Visit {item.visit_id}, trust now {item.trust_score}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
