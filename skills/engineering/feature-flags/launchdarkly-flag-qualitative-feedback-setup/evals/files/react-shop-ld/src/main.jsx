import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';

const clientSideID = import.meta.env.VITE_LD_CLIENT_SIDE_ID;

async function start() {
  // SDK initialization is wired here.
  ReactDOM.createRoot(document.getElementById('root')).render(<App />);
}

start();
