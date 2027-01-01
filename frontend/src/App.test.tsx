import { fireEvent, render, screen } from '@testing-library/react';
import App from './App.tsx';

describe('App navigation', () => {
  beforeEach(() => {
    window.location.hash = '';
  });

  it('renders the cover page first and launches the workspace on click', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'BriefReady' })).toBeInTheDocument();
    expect(screen.getByText(/From messy request to/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: /Open workspace/i })[0]);

    expect(screen.getByLabelText(/Paste chat or email request/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze request' })).toBeInTheDocument();
  });

  it('launches workspace pre-loaded when clicking Try sample brief', () => {
    render(<App />);

    fireEvent.click(screen.getByRole('button', { name: /Try sample brief/i }));

    expect(screen.getByLabelText(/Paste chat or email request/i)).toHaveValue(
      'Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos.',
    );
  });
});
