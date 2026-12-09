import type { AiStatsSummary, PlatformStatItem } from "./types";
import { numberText } from "./display";

export const batchStatus = (value: string) =>
  ({
    success: "成功",
    partial_failed: "部分失败",
    running: "运行中",
    failed: "失败",
    pending: "待运行",
    skipped: "已跳过",
    completed: "已完成",
  })[value] || value;

function count(obj: Record<string, unknown>, ...keys: string[]): number | null {
  for (const key of keys) {
    const raw = obj[key];
    if (typeof raw !== "number" && (typeof raw !== "string" || !raw.trim())) continue;
    const n = Number(raw);
    if (Number.isFinite(n)) return n;
  }
  return null;
}

export function platformMetrics(stat: PlatformStatItem = {}) {
  const error = stat.error_summary ?? stat.last_error ?? stat.errors ?? stat.error;
  const errors = Array.isArray(error)
    ? error
        .filter(Boolean)
        .map((e) => (typeof e === "string" ? e : JSON.stringify(e)))
        .join("、")
    : typeof error === "object" && error
      ? JSON.stringify(error)
      : String(error || "");
  const duration = count(stat, "duration_seconds", "duration_sec", "elapsed_seconds", "duration_s");
  return {
    fetched: count(stat, "fetched", "fetched_count", "items_fetched", "count"),
    calls: count(stat, "api_calls", "api_call_count", "api_calls_count", "calls"),
    duration: duration == null ? "—" : numberText(duration) + " 秒",
    status: typeof stat.status === "string" ? batchStatus(stat.status) : "—",
    errors,
  };
}

export function aiMetrics(stat: AiStatsSummary = {}) {
  const input = count(
    stat,
    "funnel_input",
    "analyzed",
    "input_count",
    "candidates",
    "funnel_count",
    "input",
    "total",
  );
  const passed = count(stat, "relevant", "passed", "stage1_passed", "passed_count", "pass_count");
  const rawRate = count(stat, "pass_rate");
  const rate =
    input != null && input > 0 && passed != null
      ? (passed / input) * 100
      : rawRate == null
        ? null
        : rawRate <= 1
          ? rawRate * 100
          : rawRate;
  const usage = stat.token_usage;
  const tokens =
    count(stat, "tokens", "total_tokens", "tokens_used", "token_usage") ??
    (usage && typeof usage === "object" ? count(usage as Record<string, unknown>, "total_tokens") : null);
  return { input, passed, rate: rate == null ? "—" : numberText(rate) + "%", tokens };
}
