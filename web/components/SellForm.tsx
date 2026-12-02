"use client";

import { useState, type FormEvent } from "react";
import { ApiError, apiFetch } from "@/lib/api";
import { todayLocal } from "@/lib/buyForm";
import { SELL_REASONS } from "@/lib/constants";
import {
  emptySellForm,
  toSellPayload,
  validateSellForm,
  type SellFormErrors,
  type SellFormState,
} from "@/lib/sellForm";
import type { PositionDetail } from "@/lib/types";

type Props = {
  positionId: string;
  heldQty: number;
  firstBuyDate: string;
  onDone: () => void;
};

const field = "w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm";

export function SellForm({ positionId, heldQty, firstBuyDate, onDone }: Props) {
  const [form, setForm] = useState<SellFormState>(() => emptySellForm(todayLocal(), heldQty));
  const [errors, setErrors] = useState<SellFormErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const patch = (partial: Partial<SellFormState>) => setForm((prev) => ({ ...prev, ...partial }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = validateSellForm(form, { heldQty, firstBuyDate, today: todayLocal() });
    setErrors(found);
    setServerError(null);
    if (Object.keys(found).length > 0) return;

    setSaving(true);
    try {
      await apiFetch<PositionDetail>(`/positions/${positionId}/sell`, {
        method: "POST",
        body: JSON.stringify(toSellPayload(form)),
      });
      onDone();
    } catch (error) {
      setServerError(error instanceof ApiError ? error.detail : "저장하지 못했어요.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
      <input
        type="date"
        value={form.tradedAt}
        min={firstBuyDate}
        max={todayLocal()}
        onChange={(e) => patch({ tradedAt: e.target.value })}
        className={field}
        aria-label="매도일"
      />
      {errors.tradedAt && <p className="text-xs text-red-600">{errors.tradedAt}</p>}

      <div className="grid grid-cols-2 gap-2">
        <div>
          <input
            inputMode="numeric"
            value={form.price}
            onChange={(e) => patch({ price: e.target.value })}
            placeholder="매도가(원)"
            className={field}
            aria-label="매도가"
          />
          {errors.price && <p className="mt-1 text-xs text-red-600">{errors.price}</p>}
        </div>
        <div>
          <input
            inputMode="numeric"
            value={form.qty}
            onChange={(e) => patch({ qty: e.target.value })}
            placeholder="수량(주)"
            className={field}
            aria-label="매도 수량"
          />
          {errors.qty && <p className="mt-1 text-xs text-red-600">{errors.qty}</p>}
        </div>
      </div>

      <div>
        <div className="flex flex-wrap gap-2">
          {SELL_REASONS.map((reason) => {
            const selected = form.sellReason === reason.value;
            return (
              <button
                key={reason.value}
                type="button"
                aria-pressed={selected}
                onClick={() => patch({ sellReason: reason.value })}
                className={`rounded-full border px-3 py-1.5 text-sm ${
                  selected ? "border-zinc-900 bg-zinc-100 font-medium" : "border-zinc-300 text-zinc-700"
                }`}
              >
                {reason.label}
              </button>
            );
          })}
        </div>
        {errors.sellReason && <p className="mt-1 text-xs text-red-600">{errors.sellReason}</p>}
      </div>

      {serverError && <p className="text-sm text-red-600">{serverError}</p>}

      {/* Deliberately a quiet secondary button: this records a sale, it never nudges one. */}
      <button
        type="submit"
        disabled={saving}
        className="rounded-lg border border-zinc-300 px-4 py-2 text-sm text-zinc-700 disabled:opacity-50"
      >
        {saving ? "저장 중…" : "매도 기록 남기기"}
      </button>
    </form>
  );
}
