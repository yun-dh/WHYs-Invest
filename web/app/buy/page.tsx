"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AuthGate } from "@/components/AuthGate";
import { DisclosureCandidates } from "@/components/DisclosureCandidates";
import { ReasonFields } from "@/components/ReasonFields";
import { SellRuleFields } from "@/components/SellRuleFields";
import { StockSearch } from "@/components/StockSearch";
import { ApiError, apiFetch } from "@/lib/api";
import {
  emptyBuyForm,
  toBuyPayload,
  todayLocal,
  validateBuyForm,
  type BuyFormErrors,
  type BuyFormState,
} from "@/lib/buyForm";
import type { PositionDetail } from "@/lib/types";

const field = "w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-medium text-zinc-700">{title}</h2>
      {children}
    </section>
  );
}

function BuyForm() {
  const router = useRouter();
  const [form, setForm] = useState<BuyFormState>(() => emptyBuyForm());
  const [errors, setErrors] = useState<BuyFormErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const patch = (partial: Partial<BuyFormState>) => setForm((prev) => ({ ...prev, ...partial }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = validateBuyForm(form);
    setErrors(found);
    setServerError(null);
    if (Object.keys(found).length > 0) return;

    setSaving(true);
    try {
      await apiFetch<PositionDetail>("/positions/buy", {
        method: "POST",
        body: JSON.stringify(toBuyPayload(form)),
      });
      router.push("/");
    } catch (error) {
      setServerError(error instanceof ApiError ? error.detail : "저장하지 못했어요. 다시 시도해 주세요.");
      setSaving(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-xl flex-1 px-4 py-6">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="text-xl font-semibold">매수 기록하기</h1>
          <Link href="/" className="text-sm text-zinc-500 underline">
            보유 종목
          </Link>
        </div>

        <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
          <Section title="종목">
            <StockSearch value={form.stock} onSelect={(stock) => patch({ stock, sourceTitle: "" })} error={errors.stock} />
          </Section>

          <Section title="매수 내역">
            <input
              type="date"
              value={form.tradedAt}
              max={todayLocal()}
              onChange={(e) => patch({ tradedAt: e.target.value })}
              className={field}
              aria-label="매수일"
            />
            {errors.tradedAt && <p className="text-xs text-red-600">{errors.tradedAt}</p>}
            <div className="grid grid-cols-2 gap-2">
              <div>
                <input
                  inputMode="numeric"
                  value={form.price}
                  onChange={(e) => patch({ price: e.target.value })}
                  placeholder="매수가(원)"
                  className={field}
                  aria-label="매수가"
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
                  aria-label="수량"
                />
                {errors.qty && <p className="mt-1 text-xs text-red-600">{errors.qty}</p>}
              </div>
            </div>
          </Section>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={form.later}
              onChange={(e) => patch({ later: e.target.checked })}
            />
            이유와 팔 조건은 나중에 적을게요
          </label>

          {!form.later && (
            <>
              {form.stock && (
                <DisclosureCandidates
                  code={form.stock.code}
                  selectedTitle={form.sourceTitle}
                  onSelect={(sourceTitle) => patch({ sourceTitle })}
                />
              )}

              <Section title="왜 샀나요?">
                <ReasonFields
                  types={form.reasonTypes}
                  memo={form.memo}
                  error={errors.reasonTypes}
                  onChange={patch}
                />
              </Section>

              <Section title="팔 조건 (선택)">
                <SellRuleFields
                  targetPrice={form.targetPrice}
                  stopPrice={form.stopPrice}
                  chartPreset={form.chartPreset}
                  chartParam={form.chartParam}
                  notifyOnWeaken={form.notifyOnWeaken}
                  errors={errors}
                  onChange={patch}
                />
              </Section>
            </>
          )}

          {serverError && <p className="text-sm text-red-600">{serverError}</p>}

          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-zinc-900 px-4 py-3 text-sm font-medium text-white disabled:opacity-50"
          >
            {saving ? "저장 중…" : "기록하기"}
          </button>
        </form>
    </main>
  );
}

// The form reads today's date, so it must only render on the client after AuthGate is ready.
export default function BuyPage() {
  return (
    <AuthGate>
      <BuyForm />
    </AuthGate>
  );
}
