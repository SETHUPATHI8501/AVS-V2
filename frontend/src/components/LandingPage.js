import React from 'react';

const capabilities = [
  {
    number: '01',
    title: 'Dashboard',
    description: 'Monitor platform health, verification activity, and recent case records.',
    tag: 'PLATFORM OVERVIEW',
  },
  {
    number: '02',
    title: 'Device Management',
    description: 'Discover and review storage devices available to the platform.',
    tag: 'DEVICE INVENTORY',
  },
  {
    number: '03',
    title: 'Forensic Fingerprinting',
    description: 'Review device fingerprints, prediction results, and fingerprint history.',
    tag: 'DEVICE INTELLIGENCE',
  },
  {
    number: '04',
    title: 'Case Workflow',
    description: 'Coordinate policy planning, sanitization, verification, and evidence acquisition.',
    tag: 'CASE OPERATIONS',
  },
  {
    number: '05',
    title: 'Risk Assessment',
    description: 'Review recovery-risk assessments and the evidence supporting each result.',
    tag: 'RISK ANALYSIS',
  },
  {
    number: '06',
    title: 'Research & Benchmarks',
    description: 'Explore available research benchmarks, evaluation results, and dataset provenance.',
    tag: 'RESEARCH',
  },
  {
    number: '07',
    title: 'Certificate Generation',
    description: 'Access certificates and summaries issued through the case workflow.',
    tag: 'CERTIFICATION',
  },
  {
    number: '08',
    title: 'Settings & Audit Logs',
    description: 'Review recorded workflow events and manage supported interface preferences.',
    tag: 'GOVERNANCE',
  },
];

export default function LandingPage({ onEnter }) {
  return (
    <main className="landing-page">
      <nav className="landing-nav">
        <a className="brand-lockup" href="#home" aria-label="ASVRF home">
          <span className="brand-mark">A</span>
          <span className="brand-name">
            ASVRF
            <small>FORENSIC PLATFORM</small>
          </span>
        </a>

        <div className="landing-nav-links">
          <a href="#platform">Platform</a>
          <button className="button button-primary button-nav" onClick={onEnter}>
            Open workspace <span aria-hidden="true">↗</span>
          </button>
        </div>
      </nav>

      <section className="landing-hero" id="home">
        <div className="hero-copy">
          <div className="eyebrow">
            <span className="status-dot" />
            STORAGE ASSURANCE · RESEARCH WORKSPACE
          </div>

          <h1>
            Evidence-led storage
            <br />
            <span>verification.</span>
          </h1>

          <p className="hero-description">
            Adaptive Storage Verification &amp; Recovery Framework —
            a unified workspace for device intelligence, sanitization
            workflows, forensic evidence, and recovery-risk assessment.
          </p>

          <div className="hero-actions">
            <button className="button button-primary button-large" onClick={onEnter}>
              Enter ASVRF workspace <span aria-hidden="true">→</span>
            </button>
            <a className="text-link" href="#capabilities">
              Explore platform <span aria-hidden="true">↓</span>
            </a>
          </div>

          <div className="hero-footnote">
            <span className="footnote-line" />
            A research and verification platform
          </div>
        </div>

        <div className="hero-visual" aria-label="Illustration of a secure forensic storage workspace">
          <div className="visual-orbit orbit-one" />
          <div className="visual-orbit orbit-two" />
          <div className="visual-core">
            <div className="core-shield">
              <svg viewBox="0 0 64 64" role="img" aria-label="Shield icon">
                <path d="M32 5 53 13v16c0 14-8.5 24-21 30C19.5 53 11 43 11 29V13L32 5Z" />
                <path d="m22 31 7 7 14-15" />
              </svg>
            </div>
            <span className="core-label">ASVRF</span>
            <span className="core-caption">VERIFICATION CORE</span>
          </div>
          <div className="visual-chip chip-top">
            <span className="chip-indicator" />
            DEVICE INTELLIGENCE
          </div>
          <div className="visual-chip chip-bottom">
            <span className="chip-indicator chip-indicator-blue" />
            EVIDENCE &amp; RISK ANALYSIS
          </div>
          <div className="visual-coordinate">SECURE · TRACEABLE · EVIDENCE-LED</div>
        </div>
      </section>

      <section className="platform-strip" id="platform">
        <div>
          <span className="strip-label">PLATFORM APPROACH</span>
          <strong>From device discovery to evidence-backed assessment.</strong>
        </div>
        <div className="strip-items">
          <span>01 / IDENTIFY</span>
          <span>02 / VERIFY</span>
          <span>03 / ASSESS</span>
          <span>04 / DOCUMENT</span>
        </div>
      </section>

      <section className="capabilities-section" id="capabilities">
        <div className="section-heading">
          <div>
            <span className="eyebrow">ASVRF WORKSPACE</span>
            <h2>One platform. Eight capabilities.</h2>
          </div>
          <p>
            Enter the workspace to access the platform modules.
            Available functions depend on the connected backend and recorded data.
          </p>
        </div>

        <div className="capability-grid">
          {capabilities.map((item) => (
            <article className="capability-card" key={item.number}>
              <div className="capability-card-top">
                <span className="capability-number">{item.number}</span>
                <span className="capability-arrow" aria-hidden="true">↗</span>
              </div>
              <div>
                <span className="capability-tag">{item.tag}</span>
                <h3>{item.title}</h3>
                <p>{item.description}</p>
              </div>
            </article>
          ))}
        </div>

        <div className="landing-bottom-cta">
          <div>
            <span className="eyebrow">READY TO BEGIN?</span>
            <h2>Explore your Adaptive Sanitation workspace.</h2>
          </div>
          
        </div>
      </section>

      <footer className="landing-footer">
        <span>ASVRF <span className="footer-muted">Adaptive Storage Verification &amp; Recovery Framework</span></span>
        <span className="footer-muted">Research platform · Evidence-led workflow</span>
      </footer>
    </main>
  );
}


