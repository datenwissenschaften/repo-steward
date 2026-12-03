import { post } from "./api";

function keyBytes(key: string): Uint8Array<ArrayBuffer> {
  const padded = (key + "=".repeat((4 - (key.length % 4)) % 4))
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  return Uint8Array.from(atob(padded), (character) => character.charCodeAt(0));
}

export function pushSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window;
}

// a subscription the browser already holds is sent again, so the steward keeps it after a reinstall
export async function knownSubscription(csrf: string): Promise<boolean> {
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.getSubscription();
  if (subscription === null) {
    return false;
  }
  await post("/push", subscription.toJSON(), csrf);
  return true;
}

export async function subscribe(vapid: string, csrf: string): Promise<void> {
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(vapid),
  });
  await post("/push", subscription.toJSON(), csrf);
}
