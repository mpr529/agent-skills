// Existing feedback helper.
export function sendFeedback(client: { track: (key: string, data?: unknown) => void }, text: string) {
  client.track('$ld:feedback', { text });
}
