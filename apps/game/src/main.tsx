import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { AuthenticatedApp } from './runtime/AuthenticatedApp.tsx';
import './styles.css';

const container = document.getElementById('root');

if (container === null) {
  throw new Error('Game client root element is missing.');
}

createRoot(container).render(
  <StrictMode>
    <AuthenticatedApp />
  </StrictMode>,
);
