export interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/**
 * Formats a hotkey for display, for example `"ctrl+shift+s"` becomes `"CTRL+SHIFT+S"`.
 * The key is not validated.
 */
export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key
    .split("+")
    .map((part) => part.toUpperCase())
    .join("+");
}
