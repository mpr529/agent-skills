import Header from './components/Header.jsx';
import CheckoutSummary from './components/CheckoutSummary.jsx';

export default function App() {
  return (
    <main>
      <Header />
      <CheckoutSummary items={[{ name: 'Notebook', price: 12.5 }]} />
    </main>
  );
}
