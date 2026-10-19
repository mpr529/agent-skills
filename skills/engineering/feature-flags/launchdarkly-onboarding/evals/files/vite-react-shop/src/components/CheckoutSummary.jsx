export default function CheckoutSummary({ items }) {
  const total = items.reduce((sum, item) => sum + item.price, 0);
  return (
    <section>
      <h2>Order summary</h2>
      <p>Total: ${total.toFixed(2)}</p>
      <button type="button">Checkout</button>
    </section>
  );
}
