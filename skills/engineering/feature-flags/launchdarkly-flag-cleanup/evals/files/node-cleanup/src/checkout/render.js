import { ldClient } from '../ldClient.js';

export async function renderCheckout(context, cart) {
  const newCheckoutFlow = await ldClient.boolVariation('new-checkout-flow', context, false);
  if (newCheckoutFlow) {
    return { layout: 'new', cart };
  }
  return { layout: 'legacy', cart };
}
