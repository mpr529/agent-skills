export interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

export function formatHotkey(hotkey: Hotkey): string {
  return hotkey.key
    .split("+")
    .map((part) => part.toUpperCase())
    .join("+");
}
