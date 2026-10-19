import { ldClient } from './ldClient.js';

export async function chargeFor(order, context) {
  const useV2 = await ldClient.boolVariation('billing-v2', context, true);
  if (useV2) {
    return chargeV2(order);
  } else {
    return chargeV1(order);
  }
}

function chargeV1(order) {
  return { provider: 'v1', amount: order.amount };
}

function chargeV2(order) {
  return { provider: 'v2', amount: order.amount };
}
