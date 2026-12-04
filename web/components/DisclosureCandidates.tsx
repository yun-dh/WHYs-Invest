"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatDateKR } from "@/lib/format";
import type { DisclosureHit } from "@/lib/types";

type Props = {
  code: string;
  selectedTitle: string;
  onSelect: (title: string) => void;
};

/** Recent DART disclosures as optional "why I bought" candidates. Never blocks the form. */
export function DisclosureCandidates({ code, selectedTitle, onSelect }: Props) {
  const [loaded, setLoaded] = useState<{ code: string; hits: DisclosureHit[] } | null>(null);

  useEffect(() => {
    let stale = false;
    apiFetch<DisclosureHit[]>(`/stocks/${encodeURIComponent(code)}/disclosures`)
      .then((hits) => {
        if (!stale) setLoaded({ code, hits });
      })
      .catch(() => {
        // A failed lookup is the same as "nothing to suggest".
        if (!stale) setLoaded({ code, hits: [] });
      });
    return () => {
      stale = true;
    };
  }, [code]);

  // Hits for a previous stock must not flash while the new stock's list loads.
  const hits = loaded?.code === code ? loaded.hits : [];
  if (hits.length === 0) return null;

  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-medium text-zinc-700">혹시 이 공시 때문인가요? (선택)</h2>
      <ul className="flex flex-col gap-2">
        {hits.map((hit) => {
          const selected = hit.title === selectedTitle;
          return (
            <li key={`${hit.date}-${hit.title}`}>
              <button
                type="button"
                aria-pressed={selected}
                onClick={() => onSelect(selected ? "" : hit.title)}
                className={`flex w-full flex-col rounded-lg border px-3 py-2 text-left text-sm ${
                  selected ? "border-zinc-900 bg-zinc-50" : "border-zinc-300 hover:bg-zinc-50"
                }`}
              >
                <span>{hit.title}</span>
                <span className="text-xs text-zinc-500">{formatDateKR(hit.date)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
