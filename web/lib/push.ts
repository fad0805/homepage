import { apiFetch } from "@/lib/api";

export interface PushPublicKey {
  enabled: boolean;
  public_key: string | null;
}

export interface PushTestResult {
  total: number;
  sent: number;
  failed: number;
  message: string | null;
}

export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

function urlBase64ToUint8Array(value: string): Uint8Array {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  const base64 = (value + padding)
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const raw = window.atob(base64);
  const output = new Uint8Array(raw.length);
  for (let index = 0; index < raw.length; index += 1) {
    output[index] = raw.charCodeAt(index);
  }
  return output;
}

async function ensureServiceWorker(): Promise<ServiceWorkerRegistration> {
  const existing = await navigator.serviceWorker.getRegistration("/");
  if (existing) return existing;
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  return navigator.serviceWorker.ready;
}

export async function currentPushSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  if (!registration) return null;
  return registration.pushManager.getSubscription();
}

export async function pushPermission(): Promise<NotificationPermission> {
  if (!pushSupported()) return "denied";
  return Notification.permission;
}

async function postSubscription(
  subscription: PushSubscription,
): Promise<void> {
  const json = subscription.toJSON();
  const p256dh = json.keys?.p256dh;
  const auth = json.keys?.auth;
  if (!p256dh || !auth) {
    throw new Error("브라우저 구독 키를 읽지 못했습니다. 다시 시도해주세요.");
  }
  await apiFetch("/api/push/subscribe", {
    method: "POST",
    body: JSON.stringify({
      endpoint: subscription.endpoint,
      keys: { p256dh, auth },
      user_agent: navigator.userAgent.slice(0, 512),
    }),
  });
}

/** Re-send an existing browser subscription so the server can store it again. */
export async function syncPushSubscription(
  subscription: PushSubscription,
): Promise<void> {
  await postSubscription(subscription);
}

export async function subscribeToPush(): Promise<PushSubscription> {
  if (!pushSupported()) {
    throw new Error("이 브라우저는 웹 푸시 알림을 지원하지 않습니다.");
  }

  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new Error(
      "브라우저 알림 권한이 거부되었습니다. 주소창의 사이트 설정에서 허용해주세요.",
    );
  }

  const config = await apiFetch<PushPublicKey>("/api/push/public-key");
  const publicKey = config.public_key;
  if (!config.enabled || !publicKey) {
    throw new Error(
      "서버에 알림 키가 설정되지 않았습니다. 관리자에게 문의해주세요.",
    );
  }

  const registration = await ensureServiceWorker();
  const existing = await registration.pushManager.getSubscription();
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(
        publicKey,
      ) as BufferSource,
    }));

  await postSubscription(subscription);
  return subscription;
}

export async function unsubscribeFromPush(): Promise<void> {
  if (!pushSupported()) return;
  const registration = await navigator.serviceWorker.getRegistration("/");
  const subscription = registration
    ? await registration.pushManager.getSubscription()
    : null;
  if (!subscription) return;

  const endpoint = subscription.endpoint;
  // Remove the server record first. If this fails, the browser subscription
  // stays active so the two sides do not drift apart.
  await apiFetch("/api/push/subscribe", {
    method: "DELETE",
    body: JSON.stringify({ endpoint }),
  });
  try {
    await subscription.unsubscribe();
  } catch (reason) {
    // The browser kept the subscription; restore the server row so a later
    // test/send does not silently lose this device.
    await postSubscription(subscription).catch(() => undefined);
    throw reason;
  }
}

export async function sendTestPush(): Promise<PushTestResult> {
  return apiFetch<PushTestResult>("/api/push/test", { method: "POST" });
}
