export function trackEvent(eventName: string, payload?: Record<string, unknown>) {
  if (typeof window !== "undefined" && typeof CustomEvent !== "undefined") {
    window.dispatchEvent(
      new CustomEvent("analytics", { detail: { eventName, ...payload } }),
    );
  }
}
