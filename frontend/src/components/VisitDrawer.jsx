// Slide-over visit workflow: prep card, simulated check-in, checklist, trust result.
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, Camera, Check, LocateFixed, MapPin, RefreshCw,
  ShieldCheck, Timer, X,
} from "lucide-react";
import { getJson, postForm, postJson } from "../api.js";
import {
  acquireLocation, describeGeoError, distanceMeters, gpsSupport,
} from "../location.js";
import { StatusPill, formatInr } from "./ui.jsx";

const LOCATIONS = [
  { label: "At the counter (about 10 m)", meters: 10 },
  { label: "Next door (about 90 m)", meters: 90 },
  { label: "Down the street (about 250 m)", meters: 250 },
  { label: "Checking in from the car (about 600 m)", meters: 600 },
];
const ACCURACY = [10, 30, 80, 150];
const DWELL = [
  { label: "1 minute", seconds: 60 },
  { label: "4 minutes", seconds: 240 },
  { label: "8 minutes", seconds: 480 },
  { label: "15 minutes", seconds: 900 },
];

function Sparkline({ billing }) {
  const width = 280;
  const height = 64;
  const pad = 6;
  const max = Math.max(...billing.map((m) => m.value), 1);
  const step = (width - pad * 2) / Math.max(billing.length - 1, 1);
  const points = billing.map((m, idx) => [
    pad + idx * step,
    height - pad - (m.value / max) * (height - pad * 2),
  ]);
  const line = points.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
  const last = points[points.length - 1];
  return (
    <div>
      <svg
        viewBox={"0 0 " + width + " " + height}
        className="h-16 w-full"
        role="img"
        aria-label="Six month billing trend"
      >
        <polyline
          points={line}
          fill="none"
          stroke="#475569"
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {points.map((p, idx) => (
          <circle key={idx} cx={p[0]} cy={p[1]} r="2.5" fill="#94a3b8" />
        ))}
        <circle cx={last[0]} cy={last[1]} r="4" fill="#0f172a" />
      </svg>
      <div className="mt-1 flex justify-between text-[10px] text-slate-400">
        {billing.map((m) => (
          <span key={m.month} className="text-center">
            {m.month.slice(5)}
            <br />
            <span className="text-slate-500">
              {m.value > 0 ? formatInr(m.value) : "0"}
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}

function readDemoMode() {
  try {
    return window.localStorage.getItem("fieldbeat_demo_location") === "1";
  } catch {
    return false;
  }
}

function localIsoNow() {
  const shifted = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
  return shifted.toISOString().slice(0, 19);
}

function formatClock(seconds) {
  const m = Math.floor(seconds / 60);
  const sec = seconds % 60;
  return m + ":" + String(sec).padStart(2, "0");
}

function Field({ item, value, onChange }) {
  const base =
    "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm " +
    "outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200";
  if (item.type === "choice") {
    return (
      <div className="flex flex-wrap gap-2">
        {item.options.map((option) => (
          <button
            key={option}
            type="button"
            onClick={() => onChange(option)}
            className={
              "rounded-full border px-3 py-1.5 text-sm " +
              (value === option
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")
            }
          >
            {option}
          </button>
        ))}
      </div>
    );
  }
  if (item.type === "date") {
    return (
      <input
        type="date"
        className={base}
        value={value || ""}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  if (item.type === "number") {
    return (
      <input
        type="number"
        min="0"
        className={base}
        value={value || ""}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  return (
    <input
      type="text"
      className={base}
      placeholder="Type a short note"
      value={value || ""}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

export default function VisitDrawer({ outletId, bdmId, onClose, onLogged }) {
  const [outlet, setOutlet] = useState(null);
  const [error, setError] = useState(null);
  const [locationIdx, setLocationIdx] = useState(0);
  const [accuracy, setAccuracy] = useState(30);
  const [dwellIdx, setDwellIdx] = useState(2);
  const [checkedIn, setCheckedIn] = useState(null);
  const [answers, setAnswers] = useState({});
  const [notes, setNotes] = useState("");
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [demoMode, setDemoMode] = useState(readDemoMode);
  const [locating, setLocating] = useState(false);
  const [geoError, setGeoError] = useState(null);
  const [photo, setPhoto] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [photoError, setPhotoError] = useState(null);
  const [resent, setResent] = useState(false);

  const toggleDemo = (value) => {
    setDemoMode(value);
    setGeoError(null);
    try {
      window.localStorage.setItem("fieldbeat_demo_location", value ? "1" : "0");
    } catch {
      // Storage can be blocked; the toggle still works for this session.
    }
  };

  const loadOutlet = useCallback(() => {
    return getJson("/api/outlets/" + outletId)
      .then(setOutlet)
      .catch((err) => setError(err.message));
  }, [outletId]);

  useEffect(() => {
    setOutlet(null);
    setResult(null);
    setCheckedIn(null);
    setAnswers({});
    setNotes("");
    setElapsed(0);
    setPhoto(null);
    setPhotoError(null);
    setGeoError(null);
    setResent(false);
    loadOutlet();
  }, [outletId, loadOutlet]);

  const timing = Boolean(checkedIn) && !result;
  useEffect(() => {
    if (!timing) {
      return undefined;
    }
    const id = window.setInterval(() => setElapsed((v) => v + 1), 1000);
    return () => window.clearInterval(id);
  }, [timing]);

  const markDone = async (visitId) => {
    try {
      await postJson("/api/followups/" + visitId + "/done");
      await loadOutlet();
    } catch (err) {
      setError(err.message);
    }
  };

  const missing = useMemo(() => {
    if (!outlet) {
      return [];
    }
    return outlet.checklist.filter(
      (item) => item.required && !String(answers[item.id] || "").trim()
    );
  }, [outlet, answers]);

  const checkIn = async () => {
    if (demoMode) {
      const base = outlet.has_coords
        ? { lat: outlet.lat, lng: outlet.lng }
        : { lat: 11.0, lng: 78.0 };
      const meters = LOCATIONS[locationIdx].meters;
      setCheckedIn({
        lat: base.lat + meters / 111000,
        lng: base.lng,
        accuracy_m: accuracy,
        meters,
        source: "simulated",
        at: Date.now(),
      });
      return;
    }
    setLocating(true);
    setGeoError(null);
    try {
      const fix = await acquireLocation();
      const meters = outlet.has_coords
        ? Math.round(distanceMeters(fix.lat, fix.lng, outlet.lat, outlet.lng))
        : null;
      setCheckedIn({
        lat: fix.lat,
        lng: fix.lng,
        accuracy_m: Math.round(fix.accuracy),
        meters,
        source: "gps",
        at: Date.now(),
      });
    } catch (err) {
      setGeoError(describeGeoError(err));
    } finally {
      setLocating(false);
    }
  };

  const takePhoto = async (event) => {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    setUploading(true);
    setPhotoError(null);
    try {
      const form = new FormData();
      form.append("outlet_id", outletId);
      form.append("client_local_time", localIsoNow());
      form.append("file", file);
      const info = await postForm("/api/photos", form);
      setPhoto({ ...info, preview: URL.createObjectURL(file) });
    } catch (err) {
      setPhoto(null);
      setPhotoError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const resend = async () => {
    try {
      await postJson(
        "/api/visits/" + result.visit_id + "/resend-confirmation"
      );
      setResent(true);
    } catch (err) {
      setError(err.message);
    }
  };

  const submit = async () => {
    setSubmitting(true);
    try {
      const dwell =
        checkedIn.source === "simulated"
          ? DWELL[dwellIdx].seconds
          : Math.round((Date.now() - checkedIn.at) / 1000);
      const payload = await postJson("/api/visits", {
        bdm_id: bdmId,
        outlet_id: outletId,
        lat: checkedIn.lat,
        lng: checkedIn.lng,
        accuracy_m: checkedIn.accuracy_m,
        dwell_sec: dwell,
        checklist_answers: answers,
        notes,
        photo_id: photo ? photo.photo_id : null,
        location_source: checkedIn.source,
      });
      setResult(payload);
      onLogged();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-30 flex justify-end">
      <button
        type="button"
        aria-label="Close"
        className="absolute inset-0 bg-slate-900/40"
        onClick={onClose}
      />
      <aside className="relative flex h-full w-full max-w-lg flex-col overflow-y-auto border-l border-slate-200 bg-slate-50 shadow-xl">
        <header className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold text-slate-900">
              {outlet ? outlet.name : "Loading outlet"}
            </h2>
            {outlet && (
              <p className="text-xs text-slate-500">
                {outlet.type}, {outlet.town}, credit{" "}
                {outlet.credit_days === null ? "unknown" : outlet.credit_days + " days"}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {outlet && <StatusPill value={outlet.segment} />}
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
              aria-label="Close panel"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </header>

        {error && (
          <div className="m-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {outlet && (
          <div className="space-y-4 p-4">
            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Prep card: 6-month trend
              </h3>
              <Sparkline billing={outlet.billing} />
              <div className="mt-3 flex flex-wrap gap-1.5">
                {outlet.reasons.map((reason) => (
                  <span
                    key={reason}
                    className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-600"
                  >
                    {reason}
                  </span>
                ))}
              </div>
              <p className="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
                <span className="font-semibold">Talking point. </span>
                {outlet.talking_point}
              </p>
              {outlet.open_actions && outlet.open_actions.length > 0 && (
                <div className="mt-3">
                  <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Open actions
                  </h4>
                  <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
                    {outlet.open_actions.map((action) => (
                      <li
                        key={action.visit_id}
                        className="flex items-center justify-between gap-3 px-3 py-2"
                      >
                        <span className="min-w-0 text-sm text-slate-700">
                          {action.text}
                          <span className="block text-xs text-slate-400">
                            from {action.visit_date}
                          </span>
                        </span>
                        <button
                          type="button"
                          onClick={() => markDone(action.visit_id)}
                          className="flex shrink-0 items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Check className="h-3.5 w-3.5" />
                          Done
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {outlet.cluster_peers.length > 0 && (
                <div className="mt-3 flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    Shares a wall with {outlet.cluster_peers
                      .map((peer) => peer.name)
                      .join(", ")}
                    . GPS cannot show which shop you are in, so the owner will
                    be asked to confirm this visit.
                  </span>
                </div>
              )}
              {!outlet.has_coords && (
                <p className="mt-3 text-xs text-slate-500">
                  No location is on file for this outlet, so distance cannot
                  be checked.
                </p>
              )}
              <h4 className="mb-1 mt-4 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Recent visits
              </h4>
              {outlet.recent_visits.length === 0 ? (
                <p className="text-sm text-slate-500">
                  No visit in the last 3 months.
                </p>
              ) : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {outlet.recent_visits.map((visit) => (
                    <li
                      key={visit.visit_id}
                      className="flex items-center justify-between py-1.5"
                    >
                      <span className="text-slate-700">
                        {visit.visit_date}, {visit.purpose || "Visit"}
                        {visit.remarks ? ", " + visit.remarks : ""}
                      </span>
                      <StatusPill value={visit.trust_score} />
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {!result && (
              <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    <MapPin className="h-4 w-4" />
                    Check in
                  </h3>
                  {!checkedIn && (
                    <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-500">
                      <input
                        type="checkbox"
                        checked={demoMode}
                        onChange={(event) => toggleDemo(event.target.checked)}
                      />
                      Demo mode (simulate location)
                    </label>
                  )}
                </div>
                {!checkedIn ? (
                  <div className="space-y-3">
                    {demoMode ? (
                      <>
                        <label className="block text-sm text-slate-700">
                          Where are you standing?
                          <select
                            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                            value={locationIdx}
                            onChange={(event) =>
                              setLocationIdx(Number(event.target.value))
                            }
                          >
                            {LOCATIONS.map((item, idx) => (
                              <option key={item.label} value={idx}>
                                {item.label}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="block text-sm text-slate-700">
                          GPS accuracy
                          <select
                            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                            value={accuracy}
                            onChange={(event) =>
                              setAccuracy(Number(event.target.value))
                            }
                          >
                            {ACCURACY.map((value) => (
                              <option key={value} value={value}>
                                Within {value} m
                              </option>
                            ))}
                          </select>
                        </label>
                      </>
                    ) : (
                      <p className="text-sm text-slate-600">
                        {gpsSupport() ||
                          "FieldBeat reads your phone's location when you check in. Stand at the counter first."}
                      </p>
                    )}
                    {geoError && (
                      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
                        {geoError}
                      </p>
                    )}
                    <button
                      type="button"
                      onClick={checkIn}
                      disabled={locating}
                      className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      <LocateFixed className="h-4 w-4" />
                      {locating
                        ? "Finding your location"
                        : "Check in at this outlet"}
                    </button>
                  </div>
                ) : (
                  <div className="space-y-2 text-sm text-slate-700">
                    <p>
                      {checkedIn.source === "gps" ? "Location captured" : "Checked in (simulated)"}
                      {checkedIn.meters !== null
                        ? ", " + checkedIn.meters + " m from the outlet"
                        : ", outlet has no location on file"}
                      , accuracy {checkedIn.accuracy_m} m.
                    </p>
                    {checkedIn.source === "gps" && checkedIn.meters > 150 && (
                      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800">
                        You look far from the outlet. The visit can still be
                        logged, but it will score lower.
                      </p>
                    )}
                  </div>
                )}
              </section>
            )}

            {checkedIn && !result && (
              <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Checklist ({outlet.checklist.length} items)
                  </h3>
                  <span
                    className="flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs tabular-nums text-slate-600"
                    aria-label="Time on checklist"
                  >
                    <Timer className="h-3.5 w-3.5" />
                    {formatClock(elapsed)}
                    <span className="text-slate-400">target 1:00</span>
                  </span>
                </div>
                {outlet.checklist.map((item, idx) => (
                  <div key={item.id}>
                    <p className="mb-1.5 text-sm font-medium text-slate-800">
                      {idx + 1}. {item.label}
                      {!item.required && (
                        <span className="ml-1 text-xs font-normal text-slate-400">
                          optional
                        </span>
                      )}
                    </p>
                    <Field
                      item={item}
                      value={answers[item.id]}
                      onChange={(value) =>
                        setAnswers((prev) => ({ ...prev, [item.id]: value }))
                      }
                    />
                  </div>
                ))}
                <label className="block text-sm font-medium text-slate-800">
                  Notes
                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(event) => setNotes(event.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
                  />
                </label>
                <div className="rounded-lg border border-slate-200 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-slate-800">
                        Storefront photo
                        <span className="ml-1 text-xs font-normal text-slate-400">
                          optional, adds trust
                        </span>
                      </p>
                      <p className="text-xs text-slate-500">
                        Shop board visible, taken now.
                      </p>
                    </div>
                    <label className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
                      <Camera className="h-4 w-4" />
                      {photo ? "Retake" : uploading ? "Checking" : "Take photo"}
                      <input
                        type="file"
                        accept="image/*"
                        capture="environment"
                        className="sr-only"
                        onChange={takePhoto}
                        disabled={uploading}
                        aria-label="Take storefront photo"
                      />
                    </label>
                  </div>
                  {photoError && (
                    <p className="mt-2 text-sm text-red-700">{photoError}</p>
                  )}
                  {photo && (
                    <div className="mt-3 flex gap-3">
                      <img
                        src={photo.preview}
                        alt="Storefront preview"
                        className="h-20 w-20 shrink-0 rounded-lg object-cover"
                      />
                      <ul className="min-w-0 space-y-1 text-xs text-slate-600">
                        {photo.reasons.map((reason) => (
                          <li key={reason[0]}>
                            {reason[0]}
                            {reason[1] !== 0 && (
                              <span className="text-slate-400">
                                {" "}({reason[1] > 0 ? "+" : ""}{reason[1]})
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
                {checkedIn.source === "simulated" && (
                <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3 text-sm text-slate-600">
                  <label className="block">
                    Demo control: time spent at the counter
                    <select
                      className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                      value={dwellIdx}
                      onChange={(event) =>
                        setDwellIdx(Number(event.target.value))
                      }
                    >
                      {DWELL.map((item, idx) => (
                        <option key={item.label} value={idx}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                )}
                <button
                  type="button"
                  disabled={missing.length > 0 || submitting}
                  onClick={submit}
                  className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {missing.length > 0
                    ? missing.length + " required item" +
                      (missing.length === 1 ? "" : "s") + " left"
                    : submitting
                    ? "Saving"
                    : "Submit visit"}
                </button>
              </section>
            )}

            {result && (
              <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <ShieldCheck className="h-5 w-5 text-slate-500" />
                    Visit logged
                  </h3>
                  <StatusPill value={result.trust_score} />
                </div>
                <ul className="space-y-1.5 text-sm text-slate-700">
                  {result.reasons.map((reason) => (
                    <li key={reason[0]} className="flex justify-between gap-3">
                      <span>{reason[0]}</span>
                      <span className="shrink-0 text-slate-400">
                        {reason[1] > 0 ? "+" : ""}
                        {reason[1] !== 0 ? reason[1] : ""}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
                  {result.confirmation ? (
                    result.confirmation.channel === "mock" ? (
                      <p>
                        An owner confirmation was queued (
                        {result.confirmation.reason.toLowerCase()}).{" "}
                        <a
                          href="/owner-inbox"
                          target="_blank"
                          rel="noreferrer"
                          className="font-medium text-slate-900 underline"
                        >
                          Open the owner phone
                        </a>{" "}
                        to answer it as the owner.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        <p>
                          Owner confirmation requested by{" "}
                          {result.confirmation.channel === "whatsapp"
                            ? "WhatsApp"
                            : "SMS"}{" "}
                          ({result.confirmation.reason.toLowerCase()}). The
                          link works for 48 hours.
                        </p>
                        <button
                          type="button"
                          onClick={resend}
                          disabled={resent}
                          className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {resent ? "Sent again" : "Send again"}
                        </button>
                      </div>
                    )
                  ) : (
                    <p>No owner confirmation is needed for this visit.</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={onClose}
                  className="w-full rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Back to beat
                </button>
              </section>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
