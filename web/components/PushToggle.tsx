"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { type PushUiState, pushState, urlBase64ToUint8Array } from "@/lib/pushState";

const KEY = process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY;

const COPY: Record<"unsupported" | "ios-install" | "denied", string> = {
  unsupported: "이 브라우저는 푸시 알림을 지원하지 않아요",
  "ios-install": "iPhone은 Safari 공유 → 홈 화면에 추가 후, 홈 화면 앱에서 켤 수 있어요",
  denied: "알림 권한이 꺼져 있어요. 브라우저 설정에서 허용해 주세요",
};

async function readState(): Promise<PushUiState> {
  const supported = "serviceWorker" in navigator && "PushManager" in window && !!KEY;
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone =
    matchMedia("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true;
  let subscribed = false;
  if (supported) {
    const reg = await navigator.serviceWorker.ready;
    subscribed = !!(await reg.pushManager.getSubscription());
  }
  const permission = typeof Notification === "undefined" ? "default" : Notification.permission;
  return pushState({ supported, ios, standalone, permission, subscribed });
}

export function PushToggle() {
  const [state, setState] = useState<PushUiState | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    void readState().then(setState);
  }, []);

  async function turnOn() {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      if ((await Notification.requestPermission()) === "granted") {
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(KEY as string),
        });
        try {
          await apiFetch("/push/subscriptions", { method: "POST", body: JSON.stringify(sub.toJSON()) });
        } catch (e) {
          await sub.unsubscribe(); // don't keep a browser subscription the server doesn't know
          throw e;
        }
      }
      setState(await readState());
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  async function turnOff() {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.getSubscription();
      if (sub) {
        await apiFetch("/push/subscriptions", { method: "DELETE", body: JSON.stringify({ endpoint: sub.endpoint }) });
        await sub.unsubscribe();
      }
      setState(await readState());
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  if (state === null) return null;
  const btn = "rounded-sm border border-rule px-3 py-1.5 text-xs disabled:opacity-50";

  return (
    <div className="mb-4 border-b border-rule pb-3 text-sm">
      {state === "on" || state === "off" ? (
        <div className="flex items-center justify-between gap-2">
          <span className={state === "on" ? "" : "text-muted"}>{state === "on" ? "푸시 알림 켜짐" : "푸시 알림 꺼짐"}</span>
          <button
            type="button"
            disabled={busy}
            onClick={() => void (state === "on" ? turnOff() : turnOn())}
            className={btn}
          >
            {state === "on" ? "끄기" : "켜기"}
          </button>
        </div>
      ) : (
        <p className="text-muted">{COPY[state]}</p>
      )}
      {failed && <p className="mt-1 text-xs text-up">처리하지 못했어요. 다시 시도해 주세요.</p>}
    </div>
  );
}
