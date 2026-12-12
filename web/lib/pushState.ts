export type PushEnv = {
  supported: boolean;
  ios: boolean;
  standalone: boolean;
  permission: "default" | "granted" | "denied";
  subscribed: boolean;
};

export type PushUiState = "unsupported" | "ios-install" | "denied" | "off" | "on";

export function pushState(env: PushEnv): PushUiState {
  if (env.ios && !env.standalone) return "ios-install";
  if (!env.supported) return "unsupported";
  if (env.permission === "denied") return "denied";
  return env.subscribed ? "on" : "off";
}

export function urlBase64ToUint8Array(base64Url: string): Uint8Array<ArrayBuffer> {
  const padded = base64Url.padEnd(base64Url.length + ((4 - (base64Url.length % 4)) % 4), "=");
  const raw = atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}
