import { REASON_TYPES, labelOf } from "./constants";

export type Badge = { label: string; tone: "ok" | "warn" | "muted" };

export function reasonBadge(status: "keep" | "review" | null, hasReason: boolean): Badge {
  if (!hasReason) return { label: "이유 없음", tone: "muted" };
  if (status === "review") return { label: "다시 볼 필요", tone: "warn" };
  return { label: "유지", tone: "ok" };
}

export function reasonLine(types: string[], memo: string | null): string {
  const labels = types.map((t) => labelOf(REASON_TYPES, t)).join(" · ");
  return memo && labels ? `${labels} — ${memo}` : labels;
}

export function toReasonPayload(
  edit: { types: string[]; memo: string },
  sourceTitle: string | null,
): { types: string[]; memo: string | null; source_title: string | null } {
  return { types: edit.types, memo: edit.memo.trim() || null, source_title: sourceTitle };
}
