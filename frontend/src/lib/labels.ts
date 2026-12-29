export const FLOW_LABELS_ZH: Record<string, string> = {
  export: "出口",
  import: "进口",
  re_export: "转口",
  re_import: "复进口",
};

export const HHI_LABELS_ZH: Record<string, string> = {
  unconcentrated: "分散（低集中度）",
  moderately_concentrated: "中度集中",
  highly_concentrated: "高度集中",
  unavailable: "不可用",
};

export const STATUS_LABELS_ZH: Record<string, string> = {
  observed_positive: "观测正值",
  observed_true_zero: "真实零值",
  missing: "缺失",
  unreported: "未报告",
  confidential: "保密",
  suppressed: "已隐藏",
  incompatible_unit: "单位不兼容",
  incompatible_currency: "币种不兼容",
  incompatible_basis: "口径不兼容",
  incompatible_classification: "分类不兼容",
  quarantine: "隔离队列",
  blocked: "已拦截",
  denied: "已拒绝",
  pending_review: "待审核",
  approved: "已批准",
  candidate: "候选",
  deferred: "已延期",
  active: "已启用",
  draft: "草稿",
  stale: "已过期",
  succeeded: "成功",
  failed: "失败",
  running: "运行中",
  queued: "排队中",
  error: "错误",
  source_error: "数据源错误",
  warning: "警告",
  info: "信息",
  unverified_lead: "未验证线索",
  synthetic: "合成数据",
  real_partial: "真实部分数据",
  real: "真实数据",
  partial: "部分数据",
  no_snapshot: "无快照",
  compatible: "兼容",
  matched: "已匹配",
  unmatched: "未匹配",
  excluded: "已排除",
  unknown: "未知",
};

export function formatFlowLabel(flow: string | null | undefined, chinese: boolean): string {
  const key = (flow || "").toLowerCase();
  if (!chinese) return flow || "—";
  return FLOW_LABELS_ZH[key] ?? flow ?? "—";
}

export function formatHhiLabel(classification: string | null | undefined, chinese: boolean): string {
  const key = (classification || "").toLowerCase();
  if (!chinese) return (classification || "—").replace(/_/g, " ");
  return HHI_LABELS_ZH[key] ?? (classification || "—").replace(/_/g, " ");
}
