"use client";

import { REASON_TYPES } from "@/lib/constants";

type Props = {
  types: string[];
  memo: string;
  error?: string;
  onChange: (patch: { reasonTypes?: string[]; memo?: string }) => void;
};

export function ReasonFields({ types, memo, error, onChange }: Props) {
  function toggle(value: string) {
    onChange({
      reasonTypes: types.includes(value) ? types.filter((t) => t !== value) : [...types, value],
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {REASON_TYPES.map((reason) => {
          const selected = types.includes(reason.value);
          return (
            <button
              key={reason.value}
              type="button"
              aria-pressed={selected}
              onClick={() => toggle(reason.value)}
              className={`rounded-full border px-3 py-1.5 text-sm ${
                selected
                  ? "border-zinc-900 bg-zinc-900 text-white"
                  : "border-zinc-300 text-zinc-700"
              }`}
            >
              {reason.label}
            </button>
          );
        })}
      </div>
      <input
        value={memo}
        onChange={(e) => onChange({ memo: e.target.value })}
        placeholder="한 줄 메모 (선택)  예: 단독 공급 계약 소식"
        className="rounded-lg border border-zinc-300 px-3 py-2 text-sm"
        aria-label="한 줄 메모"
      />
      {error && <p className="text-xs text-red-600">{error}</p>}
    </div>
  );
}
