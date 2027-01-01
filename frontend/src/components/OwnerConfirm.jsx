// Public page an outlet owner opens from the SMS or WhatsApp link.
import { useEffect, useState } from "react";
import { Ban, Check, CircleCheck, Clock, Link2Off } from "lucide-react";
import { getJson, postJson } from "../api.js";
import { Skeleton } from "./ui.jsx";

function Shell({ children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
          FieldBeat visit check
        </p>
        {children}
      </div>
    </div>
  );
}

function Notice({ icon: Icon, title, text }) {
  return (
    <div className="mt-4 text-center">
      <Icon className="mx-auto h-8 w-8 text-slate-400" />
      <h1 className="mt-3 text-lg font-semibold text-slate-900">{title}</h1>
      <p className="mt-1 text-sm text-slate-500">{text}</p>
    </div>
  );
}

export default function OwnerConfirm({ token }) {
  const [info, setInfo] = useState(null);
  const [problem, setProblem] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getJson("/api/confirmations/" + token)
      .then(setInfo)
      .catch((err) => setProblem(err.message));
  }, [token]);

  const answer = async (confirmed) => {
    setBusy(true);
    try {
      const res = await postJson("/api/confirmations/" + token, { confirmed });
      setDone(res.status);
    } catch (err) {
      setProblem(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (problem) {
    return (
      <Shell>
        <Notice
          icon={Link2Off}
          title="This link cannot be used"
          text={problem}
        />
      </Shell>
    );
  }
  if (!info) {
    return (
      <Shell>
        <Skeleton className="mt-4 h-40" />
      </Shell>
    );
  }
  if (done || info.status !== "Pending") {
    const status = done || info.status;
    return (
      <Shell>
        <Notice
          icon={CircleCheck}
          title="Thank you"
          text={
            status === "Confirmed"
              ? "You confirmed this visit."
              : "You said no visit happened. Your manager will follow up."
          }
        />
      </Shell>
    );
  }
  if (info.expired) {
    return (
      <Shell>
        <Notice
          icon={Clock}
          title="This request has expired"
          text="Please ask the sales team to send a new one."
        />
      </Shell>
    );
  }
  return (
    <Shell>
      <h1 className="mt-3 text-xl font-semibold tracking-tight text-slate-900">
        Did {info.bdm} visit {info.outlet}?
      </h1>
      <p className="mt-2 text-sm text-slate-500">
        Logged on {info.visit_date} at {info.check_in}. Your answer helps
        keep visit records honest.
      </p>
      <div className="mt-6 space-y-3">
        <button
          type="button"
          disabled={busy}
          onClick={() => answer(true)}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-3.5 text-base font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Check className="h-5 w-5" />
          Yes, they visited
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => answer(false)}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3.5 text-base font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <Ban className="h-5 w-5" />
          No, nobody visited
        </button>
      </div>
    </Shell>
  );
}
