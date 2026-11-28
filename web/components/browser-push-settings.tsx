"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import {
  currentPushSubscription,
  pushPermission,
  pushSupported,
  sendTestPush,
  subscribeToPush,
  syncPushSubscription,
  unsubscribeFromPush,
  type PushPublicKey,
} from "@/lib/push";

import "@/public/styles/admin/browser-push.scss";

type PushState =
  | "checking"
  | "unsupported"
  | "unconfigured"
  | "denied"
  | "off"
  | "on";

type Message = { type: "success" | "error"; text: string };

const STATE_LABELS: Record<PushState, string> = {
  checking: "확인 중",
  unsupported: "지원 안 함",
  unconfigured: "서버 미설정",
  denied: "권한 차단",
  off: "꺼짐",
  on: "켜짐",
};

export function BrowserPushSettings() {
  const [state, setState] = useState<PushState>("checking");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      if (!pushSupported()) {
        if (!cancelled) setState("unsupported");
        return;
      }
      try {
        const config = await apiFetch<PushPublicKey>("/api/push/public-key");
        if (cancelled) return;
        if (!config.enabled) {
          setState("unconfigured");
          return;
        }
        const permission = await pushPermission();
        if (permission === "denied") {
          setState("denied");
          return;
        }
        const subscription = await currentPushSubscription();
        if (subscription) {
          await syncPushSubscription(subscription).catch(() => undefined);
        }
        if (!cancelled) setState(subscription ? "on" : "off");
      } catch {
        if (!cancelled) setState("off");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSubscribe = async () => {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      await subscribeToPush();
      setState("on");
      setMessage({
        type: "success",
        text: "이 브라우저에서 알림을 받을 수 있습니다.",
      });
    } catch (reason) {
      setMessage({
        type: "error",
        text:
          reason instanceof Error
            ? reason.message
            : "브라우저 알림을 켜지 못했습니다.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleUnsubscribe = async () => {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      await unsubscribeFromPush();
      setState("off");
      setMessage({
        type: "success",
        text: "이 브라우저의 알림을 껐습니다.",
      });
    } catch (reason) {
      setMessage({
        type: "error",
        text:
          reason instanceof Error
            ? reason.message
            : "브라우저 알림을 끄지 못했습니다.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async () => {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const result = await sendTestPush();
      if (result.message) {
        setMessage({ type: "error", text: result.message });
      } else {
        setMessage({
          type: "success",
          text: `테스트 알림을 보냈습니다. (${result.sent}/${result.total})`,
        });
      }
    } catch (reason) {
      setMessage({
        type: "error",
        text:
          reason instanceof Error
            ? reason.message
            : "테스트 알림을 보내지 못했습니다.",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="admin-connections-card browser-push">
      <div className="admin-connections-card__header">
        <div>
          <h2>브라우저 알림</h2>
          <p>
            루틴과 일정 알림을 이 브라우저에서 받을지 설정합니다.
            기기마다 한 번씩 설정해주세요.
          </p>
        </div>
        <span className={`browser-push-badge is-${state}`}>
          {STATE_LABELS[state]}
        </span>
      </div>

      {message ? (
        <p className={`browser-push-message is-${message.type}`}>
          {message.text}
        </p>
      ) : null}

      {state === "checking" ? (
        <p className="browser-push-state">알림 상태를 확인하는 중...</p>
      ) : state === "unsupported" ? (
        <p className="browser-push-state">
          이 브라우저는 웹 푸시 알림을 지원하지 않습니다. Chrome,
          Edge, Firefox 또는 홈 화면에 추가한 iOS PWA에서 설정해주세요.
        </p>
      ) : state === "unconfigured" ? (
        <p className="browser-push-state">
          서버에 알림 키(VAPID)가 설정되지 않았습니다. 관리자에게
          문의해주세요.
        </p>
      ) : state === "denied" ? (
        <p className="browser-push-state">
          브라우저에서 알림 권한이 차단되어 있습니다. 주소창의 사이트
          설정에서 알림을 허용한 뒤 새로고침해주세요.
        </p>
      ) : state === "on" ? (
        <div className="browser-push-actions">
          <p className="browser-push-state is-on">
            이 브라우저에서 루틴/일정 알림을 받습니다.
          </p>
          <button
            type="button"
            className="admin-button"
            disabled={busy}
            onClick={() => void handleTest()}
          >
            테스트 알림
          </button>
          <button
            type="button"
            className="admin-button danger"
            disabled={busy}
            onClick={() => void handleUnsubscribe()}
          >
            이 브라우저에서 끄기
          </button>
        </div>
      ) : (
        <div className="browser-push-actions">
          <p className="browser-push-state">
            아직 이 브라우저에서는 알림을 받지 않습니다.
          </p>
          <button
            type="button"
            className="admin-button primary"
            disabled={busy}
            onClick={() => void handleSubscribe()}
          >
            {busy ? "설정 중..." : "브라우저 알림 켜기"}
          </button>
        </div>
      )}

      <p className="browser-push-note">
        알림 시각은 한국 시간(KST) 기준이며 서버에서 UTC로 환산해
        발송합니다. iPhone은 홈 화면에 추가한 앱에서만 알림을 받을 수
        있습니다. HTTPS 연결에서만 동작합니다.
      </p>
    </section>
  );
}
