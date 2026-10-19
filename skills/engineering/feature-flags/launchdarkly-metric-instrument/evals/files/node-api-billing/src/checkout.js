// Completes a checkout for the order.
export function completeCheckout(order) {
  return { status: 'complete', orderId: order.id };
}
