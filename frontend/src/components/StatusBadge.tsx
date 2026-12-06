import React from "react";
import { CheckCircle2, PauseCircle, XCircle } from "lucide-react";

export function StatusBadge({
  active,
  label,
}: {
  active: boolean;
  label?: string;
}) {
  const text = label || (active ? "Active" : "Inactive");
  if (active) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        {text}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-300 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
      {text === "Suspended" ? (
        <PauseCircle className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      {text}
    </span>
  );
}
