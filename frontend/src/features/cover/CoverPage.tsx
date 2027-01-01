import { ArrowRightIcon, ArrowUpRightIcon, SparkDotIcon } from '../../components/Icons.tsx';

interface CoverPageProps {
  onOpenWorkspace: (options?: { loadSample?: boolean }) => void;
}

export function CoverPage({ onOpenWorkspace }: CoverPageProps) {
  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="wrap site-header__inner">
          <a href="#top" className="brand" aria-label="BriefReady home">
            <img src="/mark.svg" alt="" width="30" height="30" className="brand__mark" />
            <span className="brand__word">BriefReady</span>
          </a>

          <nav className="site-nav" aria-label="Page sections">
            <a href="#how-it-works">How it works</a>
            <a href="#guarantees">Guarantees</a>
            <a href="#example">Example</a>
          </nav>

          <div className="site-header__actions">
            <button type="button" className="pill pill--sm" onClick={() => onOpenWorkspace()}>
              <span>Open workspace</span>
              <ArrowUpRightIcon />
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="wrap cover-main">
        <section className="cover-hero" aria-label="BriefReady overview">
          <div className="cover-hero__copy">
            <div className="kicker">
              <SparkDotIcon className="kicker__dot" />
              <span>Deterministic · Evidence-linked · Zero guessing</span>
            </div>
            <h1 className="cover-hero__title">BriefReady</h1>
            <p className="cover-hero__headline">
              From messy request to <em>evidence-linked</em> brief.
            </p>
            <p className="cover-hero__lead">
              Paste one chat message or email before work begins. Separate confirmed commitments
              from unclear wording and missing decisions—quoting the client verbatim instead of
              silently inventing scope.
            </p>

            <div className="cover-hero__actions">
              <button
                type="button"
                className="pill pill--primary"
                onClick={() => onOpenWorkspace()}
              >
                <span>Open workspace</span>
                <ArrowRightIcon />
              </button>
              <button
                type="button"
                className="link-inline cover-hero__secondary"
                onClick={() => onOpenWorkspace({ loadSample: true })}
              >
                <span>Try sample brief</span>
                <ArrowUpRightIcon />
              </button>
            </div>
          </div>

          <aside id="example" className="specimen-card" aria-label="Annotated brief specimen">
            <div className="specimen-card__head">
              <span className="mono-label">Example transformation</span>
              <span className="mono-meta">0 LLM calls</span>
            </div>

            <p className="specimen-card__input">
              “Build <mark className="source-highlight">up to five pages</mark>. We have a shop.{' '}
              <mark className="source-highlight">Leave it out</mark>. Launch{' '}
              <mark className="source-highlight">ASAP</mark>. We will send the photos.”
            </p>

            <div className="specimen-list">
              <div className="specimen-row">
                <span className="badge badge--confirmed">Confirmed</span>
                <p>Build requested pages — max 5 (never “exactly 5”)</p>
              </div>
              <div className="specimen-row">
                <span className="badge badge--edited">Client input</span>
                <p>Photos supplied by client — excluded from builder tasks</p>
              </div>
              <div className="specimen-row">
                <span className="badge badge--rejected">Exclusion</span>
                <p>Existing shop left out — no payment gateway invented</p>
              </div>
              <div className="specimen-row">
                <span className="badge badge--unclear">Unclear</span>
                <p>“ASAP” kept vague — asks for a target launch date</p>
              </div>
            </div>
          </aside>
        </section>

        <section id="how-it-works" className="cover-band" aria-labelledby="how-heading">
          <div className="cover-band__header">
            <span className="mono-label">Method</span>
            <h2 id="how-heading">How BriefReady reviews a request</h2>
          </div>

          <div className="cover-grid">
            <article className="cover-step">
              <span className="cover-step__num">01</span>
              <h3>Parse once with exact offsets</h3>
              <p>
                A single spaCy pass indexes sentences, clauses, quantities, dates, negation, and
                ownership against immutable Unicode offsets.
              </p>
            </article>
            <article className="cover-step">
              <span className="cover-step__num">02</span>
              <h3>Verify every claim independently</h3>
              <p>
                A deterministic evidence gate checks quotes, operators, polarity, exceptions, and
                conflicts. Unsupported assumptions are never promoted.
              </p>
            </article>
            <article className="cover-step">
              <span className="cover-step__num">03</span>
              <h3>Assemble editable outputs</h3>
              <p>
                Templates generate a draft brief, builder-only deliverables checklist, and
                prioritized client questions—ready to edit, undo, and copy.
              </p>
            </article>
          </div>
        </section>

        <section id="guarantees" className="cover-band" aria-labelledby="guarantees-heading">
          <div className="cover-band__header">
            <span className="mono-label">Trust boundary</span>
            <h2 id="guarantees-heading">Built to keep facts and assumptions apart</h2>
          </div>

          <div className="guarantee-table">
            <div className="guarantee-row">
              <span className="mono-label">01 · Provenance</span>
              <strong>100% quote-backed confirmation</strong>
              <p>Every confirmed requirement links directly to verbatim source text.</p>
            </div>
            <div className="guarantee-row">
              <span className="mono-label">02 · Ownership</span>
              <strong>Edits stay marked as freelancer edits</strong>
              <p>
                Manual revisions never overwrite original client quotes or inherit client
                confirmation labels.
              </p>
            </div>
            <div className="guarantee-row">
              <span className="mono-label">03 · Privacy</span>
              <strong>Ephemeral in-memory review</strong>
              <p>
                No database, no external integrations, no raw-text logging, and zero mandatory cloud
                models.
              </p>
            </div>
          </div>
        </section>

        <section className="cover-cta" aria-label="Launch BriefReady">
          <div>
            <span className="mono-label">Ready to review</span>
            <h2>Stop guessing missing scope before kickoff.</h2>
          </div>
          <button type="button" className="pill pill--primary" onClick={() => onOpenWorkspace()}>
            <span>Open workspace</span>
            <ArrowRightIcon />
          </button>
        </section>
      </main>

      <footer className="wrap site-footer">
        <div className="site-footer__brand">
          <img src="/mark.svg" alt="" width="20" height="20" />
          <span>BriefReady</span>
        </div>
        <p className="site-footer__note">
          Ephemeral in-memory analysis · Zero external integrations · React + TypeScript &amp;
          FastAPI
        </p>
      </footer>
    </div>
  );
}
