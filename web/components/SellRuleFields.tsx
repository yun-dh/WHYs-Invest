"use client";

import { CHART_PRESETS } from "@/lib/constants";

type Props = {
  targetPrice: string;
  stopPrice: string;
  chartPreset: string;
  chartParam: string;
  notifyOnWeaken: boolean;
  errors: { targetPrice?: string; stopPrice?: string; chartParam?: string };
  onChange: (
    patch: Partial<{
      targetPrice: string;
      stopPrice: string;
      chartPreset: string;
      chartParam: string;
      notifyOnWeaken: boolean;
    }>,
  ) => void;
};

const input = "w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm";

export function SellRuleFields({
  targetPrice,
  stopPrice,
  chartPreset,
  chartParam,
  notifyOnWeaken,
  errors,
  onChange,
}: Props) {
  return (
    <div className="flex flex-col gap-3">
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={notifyOnWeaken}
          onChange={(e) => onChange({ notifyOnWeaken: e.target.checked })}
        />
        산 이유가 약해지면 알려 주기
      </label>
      <p className="-mt-2 text-xs text-zinc-500">
        설정은 지금 저장되고, 실제 알림은 다음 업데이트에서 연결돼요.
      </p>

      <div className="grid grid-cols-2 gap-2">
        <div>
          <input
            inputMode="numeric"
            value={targetPrice}
            onChange={(e) => onChange({ targetPrice: e.target.value })}
            placeholder="목표가 (선택)"
            className={input}
            aria-label="목표가"
          />
          {errors.targetPrice && <p className="mt-1 text-xs text-red-600">{errors.targetPrice}</p>}
        </div>
        <div>
          <input
            inputMode="numeric"
            value={stopPrice}
            onChange={(e) => onChange({ stopPrice: e.target.value })}
            placeholder="손절가 (선택)"
            className={input}
            aria-label="손절가"
          />
          {errors.stopPrice && <p className="mt-1 text-xs text-red-600">{errors.stopPrice}</p>}
        </div>
      </div>

      <div className="flex gap-2">
        <select
          value={chartPreset}
          onChange={(e) => onChange({ chartPreset: e.target.value })}
          className={input}
          aria-label="차트 조건"
        >
          <option value="">차트 조건 없음</option>
          {CHART_PRESETS.map((preset) => (
            <option key={preset.value} value={preset.value}>
              {preset.label}
            </option>
          ))}
        </select>
        {chartPreset === "drop_pct" && (
          <input
            inputMode="numeric"
            value={chartParam}
            onChange={(e) => onChange({ chartParam: e.target.value })}
            placeholder="%"
            className="w-24 rounded-lg border border-zinc-300 px-3 py-2 text-sm"
            aria-label="하락률(%)"
          />
        )}
      </div>
      {errors.chartParam && <p className="text-xs text-red-600">{errors.chartParam}</p>}
    </div>
  );
}
