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
      <div className="flex items-center justify-between rounded-sm border border-muted/50 px-3 py-2">
        <span className="text-sm">
          {value.name} <span className="text-muted">({value.code})</span>
        </span>
        <button
          type="button"
          className="text-sm text-muted underline"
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
        className="w-full rounded-sm border border-muted/50 px-3 py-2 text-sm"
        aria-label="종목 검색"
      />
      {failed && <p className="mt-1 text-xs text-up">검색에 실패했어요. 잠시 후 다시 시도해 주세요.</p>}
      {visibleHits.length > 0 && (
        <ul className="mt-1 divide-y divide-rule rounded-sm border border-rule">
          {visibleHits.map((hit) => (
            <li key={hit.code}>
              <button
                type="button"
                className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-white"
                onClick={() => onSelect({ code: hit.code, name: hit.name })}
              >
                <span>{hit.name}</span>
                <span className="text-muted">
                  {hit.code} · {hit.market}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="mt-1 text-xs text-up">{error}</p>}
    </div>
  );
}
