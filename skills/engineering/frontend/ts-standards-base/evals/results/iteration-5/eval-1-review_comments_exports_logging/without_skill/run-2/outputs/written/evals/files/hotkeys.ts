export interface HotkeyUi {
  readonly description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/**
 * Returns the display form of a hotkey, e.g. `"ctrl+s"` becomes `"CTRL+S"`.
 * The key is not validated, so malformed input is formatted as given.
 */
export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key.toUpperCase();
}
