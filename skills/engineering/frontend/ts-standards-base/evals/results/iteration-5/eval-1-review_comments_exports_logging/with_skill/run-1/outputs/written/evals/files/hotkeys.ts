export interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/** Returns the key combination in display form, e.g. `ctrl+k` becomes `CTRL+K`. */
export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key
    .split("+")
    .map((part) => part.toUpperCase())
    .join("+");
}
