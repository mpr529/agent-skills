import { analytics } from '@workiva/analytics';
import { AmplitudeESMProvider } from '@workiva/analytics/browser-sdk';

// Application pattern — initialize analytics provider
// Replace `true` with useVariation('enable-amplitude', false) in a real app
const enableAmplitude = true;
const optOut = false;        // replace with useVariation('analytics-opt-out', false)
const enableAutocapture = false; // replace with useVariation('analytics-auto-capture', false)

if (enableAmplitude) {
  const provider = AmplitudeESMProvider.create({
    userId: 'user123',
    optOut,
    enableAutocapture,
  });

  provider.register();

  provider.setGlobalProperties({
    organization_id: 'org_123',
    workspace_id: 'workspace_456',
  });
}

const app = document.querySelector<HTMLDivElement>("#app");

if (!app) {
  throw new Error("Missing #app container");
}


app.innerHTML = `
  <main style="font-family: Inter, Arial, sans-serif; margin: 0 auto; max-width: 840px; padding: 32px 20px 48px; color: #111827;">
    <h1 style="margin-bottom: 8px;">Analytics Browser Example</h1>
    <p style="margin-top: 0; color: #4b5563; line-height: 1.5;">
      This example registers a browser analytics provider and sends a few representative events.
    </p>

    <section style="border: 1px solid #d1d5db; border-radius: 12px; padding: 16px; margin-bottom: 20px; background: #f9fafb;">
      <div style="font-size: 14px; color: #6b7280; margin-bottom: 8px;">Active provider</div>
      <div id="provider-name" style="font-weight: 700; margin-bottom: 8px;"></div>
      <div id="provider-detail" style="color: #374151; line-height: 1.5;"></div>
    </section>

    <section style="display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); margin-bottom: 20px;">
      <button id="track-page-view" style="padding: 14px 16px; border-radius: 10px; border: 1px solid #2563eb; background: #2563eb; color: white; cursor: pointer;">Track page view</button>
      <button id="track-cta-click" style="padding: 14px 16px; border-radius: 10px; border: 1px solid #2563eb; background: white; color: #2563eb; cursor: pointer;">Track CTA click</button>
      <button id="track-checkout" style="padding: 14px 16px; border-radius: 10px; border: 1px solid #2563eb; background: white; color: #2563eb; cursor: pointer;">Track checkout started</button>
      <button id="flush-events" style="padding: 14px 16px; border-radius: 10px; border: 1px solid #059669; background: #ecfdf5; color: #065f46; cursor: pointer;">Flush events</button>
    </section>

    <section style="border: 1px solid #d1d5db; border-radius: 12px; padding: 16px; background: #111827; color: #f9fafb;">
      <div style="font-weight: 700; margin-bottom: 10px;">Event log</div>
      <pre id="event-log" style="margin: 0; white-space: pre-wrap; line-height: 1.5; font-size: 13px;"></pre>
    </section>
  </main>
`;

const providerName = document.querySelector<HTMLDivElement>("#provider-name");
const providerDetail = document.querySelector<HTMLDivElement>("#provider-detail");
const eventLog = document.querySelector<HTMLPreElement>("#event-log");
const trackPageViewButton =
  document.querySelector<HTMLButtonElement>("#track-page-view");
const trackCtaClickButton =
  document.querySelector<HTMLButtonElement>("#track-cta-click");
const trackCheckoutButton =
  document.querySelector<HTMLButtonElement>("#track-checkout");
const flushEventsButton =
  document.querySelector<HTMLButtonElement>("#flush-events");

if (
  !trackPageViewButton ||
  !trackCtaClickButton ||
  !trackCheckoutButton ||
  !flushEventsButton
) {
  throw new Error("Failed to render the browser example UI");
}



trackPageViewButton.addEventListener("click", () => {
  // Do something
});

trackCtaClickButton.addEventListener("click", () => {
  analytics.track('CTA Click');
});

trackCheckoutButton.addEventListener("click", () => {
  // Do something else
});

flushEventsButton.addEventListener("click", () => {
 // Flush it
});
