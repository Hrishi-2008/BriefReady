import { render, screen } from '@testing-library/react';
import App from './App.tsx';

describe('App scaffold', () => {
  it('renders the BriefReady heading and scaffold status', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'BriefReady' })).toBeInTheDocument();
    expect(screen.getByText(/Project scaffold ready/i)).toBeInTheDocument();
  });
});
