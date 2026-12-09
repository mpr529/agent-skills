// ---- types ----
interface HotkeyUi {
  description: string;
}

export interface Hotkey {
  readonly key: string;
  readonly ui: HotkeyUi | null;
}

/**
 * formatHotkey - Formats a hotkey. Uses toUpperCase and joins with "+".
 * Used by the HotkeyMenu and the help dialog. Does not validate the key.
 * @param hotkey - the hotkey
 * @returns the string
 */
export function formatHotkey(hotkey: Hotkey): string {
  // uppercase the key
  console.log("formatting", hotkey.key);
  return hotkey.key.split("+").map((k) => k.toUpperCase()).join("+");
}
