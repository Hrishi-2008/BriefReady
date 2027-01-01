import { useEffect, useState } from 'react';
import { CoverPage } from './features/cover/CoverPage.tsx';
import { ReviewWorkspace, SAMPLE_REQUEST } from './features/review/ReviewWorkspace.tsx';

type ActiveView = 'cover' | 'workspace';

function initialViewFromHash(): ActiveView {
  if (typeof window !== 'undefined' && window.location.hash === '#workspace') {
    return 'workspace';
  }
  return 'cover';
}

function App() {
  const [view, setView] = useState<ActiveView>(initialViewFromHash);
  const [initialDraft, setInitialDraft] = useState('');

  useEffect(() => {
    function syncFromHash() {
      setView(window.location.hash === '#workspace' ? 'workspace' : 'cover');
    }
    window.addEventListener('hashchange', syncFromHash);
    return () => window.removeEventListener('hashchange', syncFromHash);
  }, []);

  function openWorkspace(options?: { loadSample?: boolean }) {
    setInitialDraft(options?.loadSample ? SAMPLE_REQUEST : '');
    setView('workspace');
    if (window.location.hash !== '#workspace') {
      window.location.hash = 'workspace';
    }
    window.scrollTo({ top: 0 });
  }

  function backToCover() {
    setInitialDraft('');
    setView('cover');
    if (window.location.hash) {
      window.history.pushState(null, '', window.location.pathname + window.location.search);
    }
    window.scrollTo({ top: 0 });
  }

  if (view === 'cover') {
    return <CoverPage onOpenWorkspace={openWorkspace} />;
  }

  return <ReviewWorkspace initialDraftText={initialDraft} onBackToCover={backToCover} />;
}

export default App;
