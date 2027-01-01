import { render, screen } from '@testing-library/react';
import App from './App.tsx';

describe('App', () => {
  it('renders the BriefReady review workspace', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'BriefReady' })).toBeInTheDocument();
    expect(screen.getByLabelText(/Paste chat or email request/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze request' })).toBeInTheDocument();
  });
});
