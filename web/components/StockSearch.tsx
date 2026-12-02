"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { StockHit } from "@/lib/types";

type Props = {
  value: { code: string; name: string } | null;
  onSelect: (stock: { code: string; name: string } | null) => void;
  error?: string;
};

export function StockSearch({ value, onSelect, error }: Props) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<StockHit[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const term = query.trim();
    if (!term) return;
    let stale = false;
    const timer = setTimeout(() => {
      apiFetch<StockHit[]>(`/stocks/search?q=${encodeURIComponent(term)}`)
        .then((result) => {
          if (stale) return;
          setHits(result);
          setFailed(false);
        })
        .catch(() => {
          if (!stale) setFailed(true);
        });
    }, 300);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [query]);

  const visibleHits = query.trim() ? hits : [];

  if (value) {
    return (
      <div className="flex items-center justify-between rounded-lg border border-zinc-300 px-3 py-2">
        <span className="text-sm">
          {value.name} <span className="text-zinc-500">({value.code})</span>
        </span>
        <button
          type="button"
          className="text-sm text-zinc-500 underline"
          onClick={() => {
            onSelect(null);
            setQuery("");
          }}
        >
          바꾸기
        </button>
      </div>
    );
  }

  return (
    <div>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="종목명 또는 종목코드"
        className="w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm"
        aria-label="종목 검색"
      />
      {failed && <p className="mt-1 text-xs text-red-600">검색에 실패했어요. 잠시 후 다시 시도해 주세요.</p>}
      {visibleHits.length > 0 && (
        <ul className="mt-1 divide-y divide-zinc-100 rounded-lg border border-zinc-200">
          {visibleHits.map((hit) => (
            <li key={hit.code}>
              <button
                type="button"
                className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-zinc-50"
                onClick={() => onSelect({ code: hit.code, name: hit.name })}
              >
                <span>{hit.name}</span>
                <span className="text-zinc-500">
                  {hit.code} · {hit.market}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  );
}
