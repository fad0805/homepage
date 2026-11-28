"use client";

import { useEffect } from "react";

export function ServiceWorkerRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;

    if (process.env.NODE_ENV !== "production") {
      // Remove a stale production worker when running the dev server, but keep
      // one that currently holds a Web Push subscription so notifications can
      // still be tested locally.
      navigator.serviceWorker
        .getRegistrations()
        .then(async (registrations) => {
          for (const registration of registrations) {
            const subscription = await registration.pushManager
              .getSubscription()
              .catch(() => null);
            if (!subscription) {
              await registration.unregister();
            }
          }
        })
        .catch(() => {
          // Registration cleanup is best-effort.
        });

      if ("caches" in window) {
        caches
          .keys()
          .then((keys) =>
            Promise.all(
              keys
                .filter((key) => key.startsWith("missing-island-static-"))
                .map((key) => caches.delete(key)),
            ),
          )
          .catch(() => {
            // Cache cleanup is best-effort.
          });
      }

      return;
    }

    const register = () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
        // The app still works without offline support.
      });
    };

    if (document.readyState === "complete") {
      register();
      return;
    }

    window.addEventListener("load", register, { once: true });

    return () => window.removeEventListener("load", register);
  }, []);

  return null;
}
