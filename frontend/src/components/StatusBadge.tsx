import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  CircleDashed,
  Clock,
  HelpCircle,
  Lock,
  ShieldAlert,
} from "lucide-react";

const STATUS_STYLE: Record<string, { bg: string; text: string; border: string; label?: string }> = {
  observed_positive: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
  },
  observed_true_zero: {
    bg: "bg-sky-50",
    text: "text-sky-800",
    border: "border-sky-200",
  },
  missing: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-300",
  },
  unreported: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-300",
  },
  confidential: {
    bg: "bg-purple-50",
    text: "text-purple-800",
    border: "border-purple-200",
  },
  blocked: {
    bg: "bg-rose-100",
    text: "text-rose-900",
    border: "border-rose-300",
  },
  source_error: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
  },
  stale: {
    bg: "bg-amber-50",
    text: "text-amber-900",
    border: "border-amber-300",
  },
  pending_review: {
    bg: "bg-amber-50",
    text: "text-amber-900",
    border: "border-amber-300",
  },
  quarantine: {
    bg: "bg-amber-100",
    text: "text-amber-900",
    border: "border-amber-300",
  },
  warning: {
    bg: "bg-amber-50",
    text: "text-amber-800",
    border: "border-amber-200",
  },
  error: {
    bg: "bg-rose-100",
    text: "text-rose-900",
    border: "border-rose-300",
  },
  approved: {
    bg: "bg-emerald-100",
    text: "text-emerald-900",
    border: "border-emerald-300",
  },
  draft: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-300",
  },
  unverified_lead: {
    bg: "bg-orange-100",
    text: "text-orange-900",
    border: "border-orange-300",
  },
  synthetic: {
    bg: "bg-amber-400/20",
    text: "text-amber-900",
    border: "border-amber-400",
  },
};

function renderIcon(key: string) {
  switch (key) {
    case "observed_positive":
    case "approved":
    case "succeeded":
      return <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "observed_true_zero":
      return <span className="code-mono text-[10px] font-bold leading-none">0</span>;
    case "blocked":
    case "denied":
      return <Ban className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "confidential":
      return <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "stale":
      return <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "error":
    case "source_error":
    case "failed":
      return <ShieldAlert className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "warning":
    case "pending_review":
    case "quarantine":
    case "unverified_lead":
    case "synthetic":
      return <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "missing":
    case "unreported":
      return <CircleDashed className="h-3 w-3 shrink-0" aria-hidden="true" />;
    default:
      return <HelpCircle className="h-3 w-3 shrink-0" aria-hidden="true" />;
  }
}

export function StatusBadge({ status, dark = false }: { status: string; dark?: boolean }) {
  const key = (status || "unknown").toLowerCase();
  const s = STATUS_STYLE[key] ?? {
    bg: dark ? "bg-slate-800" : "bg-slate-100",
    text: dark ? "text-slate-200" : "text-slate-700",
    border: dark ? "border-slate-600" : "border-slate-300",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium code-mono whitespace-nowrap ${s.bg} ${s.text} ${s.border}`}
    >
      {renderIcon(key)}
      <span>{status}</span>
    </span>
  );
}
