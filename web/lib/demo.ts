"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { getSupabase } from "./supabase";

export const isDemoUser = (user: { is_anonymous?: boolean } | null | undefined): boolean =>
  user?.is_anonymous === true;

export const shouldReseed = (isDemo: boolean, count: number, alreadyTried: boolean): boolean =>
  isDemo && count === 0 && !alreadyTried;

export const DEMO_START_ERROR = "데모를 시작하지 못했어요. 잠시 후 다시 시도해 주세요.";

export async function startDemo(): Promise<void> {
  try {
    const { error } = await getSupabase().auth.signInAnonymously();
    if (error) throw error;
    await apiFetch("/demo/seed", { method: "POST" });
  } catch {
    throw new Error(DEMO_START_ERROR);
  }
}

export function useIsDemo(): boolean {
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    const supabase = getSupabase();
    let active = true;
    void supabase.auth.getSession().then(({ data }) => {
      if (active) setDemo(isDemoUser(data.session?.user));
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, session) => {
      setDemo(isDemoUser(session?.user));
    });
    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, []);
  return demo;
}
