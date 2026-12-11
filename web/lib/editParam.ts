export function parseEditParam(value: string | null): "reason" | "sell-rule" | null {
  return value === "reason" || value === "sell-rule" ? value : null;
}
