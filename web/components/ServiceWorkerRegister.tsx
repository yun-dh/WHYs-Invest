"use client";

import { useEffect } from "react";

export function ServiceWorkerRegister() {
  useEffect(() => {
    void navigator.serviceWorker?.register("/sw.js");
  }, []);
  return null;
}
