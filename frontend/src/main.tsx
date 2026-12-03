import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './index.css';

async function start() {
  // Dev-only in-memory API (`npm run dev:mock`). `__MOCK__` is a build-time constant: false in production,
  // so this branch and the mock module are removed from the bundle.
  if (__MOCK__) {
    const { installMock } = await import('./mock/install');
    installMock();
  }
  const root = document.getElementById('root');
  if (!root) throw new Error('#root missing');
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void start();
