export interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/** Returns the key for display, with each `+`-separated part uppercased: `"ctrl+k"` becomes `"CTRL+K"`. */
export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key
    .split("+")
    .map((part) => part.toUpperCase())
    .join("+");
}
