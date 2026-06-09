import { init, track, flush, Types } from '@amplitude/analytics-node';

const AMPLITUDE_API_KEY = process.env['AMPLITUDE_API_KEY'] ?? '';

let initialized = false;

export function initAnalytics(): void {
    if (initialized) return;
    init(AMPLITUDE_API_KEY, {
        logLevel: Types.LogLevel.Warn,
    });
    initialized = true;
}

export function trackEvent(
    eventName: string,
    properties?: Record<string, unknown>,
): void {
    if (!initialized) initAnalytics();
    track(eventName, properties, { user_id: 'cli-user' });
}

export async function flushAnalytics(): Promise<void> {
    await flush();
}
