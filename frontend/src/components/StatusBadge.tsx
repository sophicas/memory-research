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
import { useI18n } from "../i18n";
import { STATUS_LABELS_ZH } from "../lib/labels";

const STATUS_STYLE: Record<string, { bg: string; text: string; border: string }> = {
  observed_positive: {
    bg: "bg-[#f0f7f6]",
    text: "text-[#0f766e]",
    border: "border-[#b8dcd8]",
  },
  observed_true_zero: {
    bg: "bg-[#f1f5f9]",
    text: "text-[#334e68]",
    border: "border-[#cbd5e1]",
  },
  missing: {
    bg: "bg-[#f4f6f8]",
    text: "text-[#64748b]",
    border: "border-[#dde2e8]",
  },
  unreported: {
    bg: "bg-[#f4f6f8]",
    text: "text-[#64748b]",
    border: "border-[#dde2e8]",
  },
  confidential: {
    bg: "bg-[#f5f3f7]",
    text: "text-[#4a3f5c]",
    border: "border-[#d8d2e1]",
  },
  blocked: {
    bg: "bg-[#fef3f2]",
    text: "text-[#b42318]",
    border: "border-[#f3c6c2]",
  },
  denied: {
    bg: "bg-[#fef3f2]",
    text: "text-[#b42318]",
    border: "border-[#f3c6c2]",
  },
  source_error: {
    bg: "bg-[#fef3f2]",
    text: "text-[#b42318]",
    border: "border-[#f3c6c2]",
  },
  failed: {
    bg: "bg-[#fef3f2]",
    text: "text-[#b42318]",
    border: "border-[#f3c6c2]",
  },
  stale: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#9a6700]",
    border: "border-[#e5cfa0]",
  },
  pending_review: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#9a6700]",
    border: "border-[#e5cfa0]",
  },
  quarantine: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#9a6700]",
    border: "border-[#e5cfa0]",
  },
  warning: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#9a6700]",
    border: "border-[#e5cfa0]",
  },
  error: {
    bg: "bg-[#fef3f2]",
    text: "text-[#b42318]",
    border: "border-[#f3c6c2]",
  },
  approved: {
    bg: "bg-[#f0f7f6]",
    text: "text-[#0f766e]",
    border: "border-[#b8dcd8]",
  },
  succeeded: {
    bg: "bg-[#f0f7f6]",
    text: "text-[#0f766e]",
    border: "border-[#b8dcd8]",
  },
  draft: {
    bg: "bg-[#f4f6f8]",
    text: "text-[#486581]",
    border: "border-[#dde2e8]",
  },
  unverified_lead: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#9a6700]",
    border: "border-[#e5cfa0]",
  },
  synthetic: {
    bg: "bg-[#fdf6e7]",
    text: "text-[#5c3d00]",
    border: "border-[#d4a74b]",
  },
  real_partial: {
    bg: "bg-[#eef3f8]",
    text: "text-[#132a42]",
    border: "border-[#9a6700]",
  },
  partial: {
    bg: "bg-[#eef3f8]",
    text: "text-[#132a42]",
    border: "border-[#9a6700]",
  },
  real: {
    bg: "bg-[#f0f7f6]",
    text: "text-[#0f766e]",
    border: "border-[#b8dcd8]",
  },
  no_snapshot: {
    bg: "bg-[#f1f5f9]",
    text: "text-[#475569]",
    border: "border-[#cbd5e1]",
  },
};

function renderIcon(key: string) {
  switch (key) {
    case "observed_positive":
    case "approved":
    case "succeeded":
    case "real":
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
    case "real_partial":
    case "partial":
      return <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />;
    case "missing":
    case "unreported":
    case "no_snapshot":
      return <CircleDashed className="h-3 w-3 shrink-0" aria-hidden="true" />;
    default:
      return <HelpCircle className="h-3 w-3 shrink-0" aria-hidden="true" />;
  }
}

export function StatusBadge({ status }: { status: string; dark?: boolean }) {
  const { chinese } = useI18n();
  const key = (status || "unknown").toLowerCase();
  const s = STATUS_STYLE[key] ?? {
    bg: "bg-[#f4f6f8]",
    text: "text-[#334e68]",
    border: "border-[#dde2e8]",
  };
  const label = chinese ? (STATUS_LABELS_ZH[key] ?? status) : status;
  return (
    <span
      title={chinese && label !== status ? status : undefined}
      className={`inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-[10px] font-medium code-mono whitespace-nowrap ${s.bg} ${s.text} ${s.border}`}
    >
      {renderIcon(key)}
      <span>{label}</span>
    </span>
  );
}
