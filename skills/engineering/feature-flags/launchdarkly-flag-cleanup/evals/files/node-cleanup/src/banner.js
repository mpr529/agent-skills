import { ldClient } from './ldClient.js';

export async function bannerTheme(context) {
  const darkMode = await ldClient.boolVariation('dark-mode', context, false);
  return darkMode ? 'dark' : 'light';
}
