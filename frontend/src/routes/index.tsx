import { Link, createFileRoute } from '@tanstack/react-router';
import { useEffect, useRef, type ReactNode } from 'react';
import { ArrowRight, CircleAlert, CircleCheck, FileSearch, FlaskConical, Flag, Github, Linkedin, Mail, Quote, Scale, TriangleAlert } from 'lucide-react';

// ---------------------------------------------------------------------------
// FILL IN: placeholder values. Each one renders with a dashed underline on the
// page (class lp-fill) until you replace it. Search this file for "FILL IN".
// ---------------------------------------------------------------------------
const RESULTS = {
  model: 'qwen/qwen3.8-27b', // FILL IN if the final run uses another model
  baselinePrompt: 'agent-v2', // FILL IN
  currentPrompt: 'agent-v3a', // FILL IN with the prompt run on the test set
  metrics: [
    { label: 'Flag precision', baseline: 'XX%', current: 'XX%' }, // FILL IN
    { label: 'Flag recall', baseline: 'XX%', current: 'XX%' }, // FILL IN
    { label: 'E/M level accuracy', baseline: 'XX%', current: 'XX%' }, // FILL IN
    { label: 'Cost per chart', baseline: '$X.XXXX', current: '$X.XXXX' }, // FILL IN
  ],
};
const CHANGES = [
  // FILL IN the before and after numbers.
  { change: 'Added a problem complexity rubric to the prompt.', effect: ['E/M level accuracy went from ', 'XX%', ' to ', 'XX%', '.'] },
  { change: 'Added rubrics for rating data and risk.', effect: ['Flag precision went from ', 'XX%', ' to ', 'XX%', '.'] },
  { change: 'Audited the synthetic labels against the AMA definitions and fixed three conditions.', effect: ['Baseline level accuracy moved from ', 'XX%', ' to ', 'XX%', ' on the corrected labels.'] },
];
const LINKS = {
  repo: 'https://github.com/hridiukani/Margin-Health',
  github: 'https://github.com/hridiukani',
  linkedin: '#', // FILL IN your LinkedIn URL
  email: 'mailto:you@example.com', // FILL IN your email address
};
const YEAR = 2026;

export const Route = createFileRoute('/')({
  head: () => ({ meta: [
    { title: 'Margin · Check the claim against the note' },
    { name: 'description', content: 'Margin checks that a billed visit level and diagnosis codes are supported by the visit note, and quotes the note for every flag. A demo on synthetic charts.' },
    { property: 'og:title', content: 'Margin · Check the claim against the note' },
    { property: 'og:description', content: 'An AI chart review demo on synthetic charts: every flag cites the note.' },
    { property: 'og:type', content: 'website' },
    { name: 'twitter:card', content: 'summary' },
  ] }),
  component: Landing,
});

const isPlaceholder = (v: string) => /X/.test(v);
const Fill = ({ v }: { v: string }) => (isPlaceholder(v) ? <span className="lp-fill" title="Placeholder: fill in">{v}</span> : <>{v}</>);

/** Fades sections in as they scroll into view. Without JS everything is simply visible. */
function useReveal() {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = root.current;
    if (!el || !('IntersectionObserver' in window)) return;
    el.classList.add('lp-js');
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add('is-visible'); io.unobserve(e.target); }
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    el.querySelectorAll('.lp-reveal').forEach((n) => io.observe(n));
    return () => io.disconnect();
  }, []);
  return root;
}

const Brand = () => <Link to="/" className="brand" aria-label="Margin home"><span className="brand-mark"><span /><span /><span /></span>margin</Link>;
const OpenDemo = ({ small }: { small?: boolean }) => <Link to="/demo" className={`lp-btn primary${small ? ' small' : ''}`}>Open the demo<ArrowRight size={15} /></Link>;
const Section = ({ id, className = '', children }: { id?: string; className?: string; children: ReactNode }) => <section id={id} className={`lp-section ${className}`}><div className="lp-wrap lp-reveal">{children}</div></section>;

function Landing() {
  const root = useReveal();
  return <div className="lp" ref={root}>
    <header className="lp-nav"><div className="lp-wrap">
      <Brand />
      <nav aria-label="Page sections"><a href="#how">How it works</a><a href="#results">Results</a><a href={LINKS.repo}>GitHub</a></nav>
      <OpenDemo small />
    </div></header>

    <main>
      <section className="lp-hero"><div className="lp-wrap">
        <div>
          <div className="lp-eyebrow">AI chart review</div>
          <h1>Check the note supports the claim before it goes out.</h1>
          <p className="lp-lead">Margin reads a visit note next to its billed codes and flags anything the note doesn't support, with a quote from the note for each flag.</p>
          <div className="lp-actions"><OpenDemo /><a className="lp-btn secondary" href={LINKS.repo}><Github size={15} />View on GitHub</a></div>
          <p className="lp-fineprint"><FlaskConical size={13} />Synthetic charts only. A demo, not for clinical or billing use.</p>
        </div>
        <ReviewMock />
      </div></section>

      <Section>
        <div className="lp-split">
          <div><div className="lp-eyebrow">The problem</div><h2>A claim can say more than the note does.</h2></div>
          <div>
            <p className="lp-body">The visit level and diagnosis codes on a claim are statements about what happened in the visit. Sometimes they claim more than the note supports: a higher level than the decision making justifies, or a diagnosis the note never addresses.</p>
            <p className="lp-body">Catching that by hand means reading every note against every claim. It is slow, and it is easy to miss things.</p>
          </div>
        </div>
      </Section>

      <Section id="how">
        <div className="lp-head"><div><div className="lp-eyebrow">How it works</div><h2>Three steps for each chart.</h2></div></div>
        <div className="lp-grid3">
          <div className="lp-card"><div className="lp-icon"><FileSearch size={19} /></div><div className="lp-step">STEP 1</div><h3>Read the note and the claim</h3><p>Margin takes the visit note and the E/M level and diagnosis codes that were billed for it.</p></div>
          <div className="lp-card"><div className="lp-icon"><Scale size={19} /></div><div className="lp-step">STEP 2</div><h3>Rate the evidence</h3><p>It rates the problems, data and risk documented in the note, then works out the visit level those ratings support.</p></div>
          <div className="lp-card"><div className="lp-icon"><Flag size={19} /></div><div className="lp-step">STEP 3</div><h3>Flag what doesn't hold up</h3><p>Each part of the claim the note doesn't support becomes a finding, with a quote from the note as evidence.</p></div>
        </div>
      </Section>

      <Section>
        <div className="lp-head"><div><div className="lp-eyebrow">Why it can be checked</div><h2>You don't have to take its word for it.</h2></div></div>
        <div className="lp-points">
          <div className="lp-point"><h3>Every flag cites the note</h3><p>Each finding quotes the note word for word. If the quote isn't in the note, the finding doesn't count.</p></div>
          <div className="lp-point"><h3>The level is calculated</h3><p>The model rates the three parts of decision making. Code applies the 2021 AMA rules to get the level, so it isn't a guess.</p></div>
          <div className="lp-point"><h3>It's scored against labels</h3><p>Every version runs on labelled synthetic charts. Prompts are tuned on one set and tested once on a held-out set.</p></div>
        </div>
      </Section>

      <Section id="results" className="lp-results">
        <div className="lp-head">
          <div><div className="lp-eyebrow">Results</div><h2>The baseline prompt against the current one.</h2></div>
          <span className="lp-fill-note"><TriangleAlert size={13} />Placeholder numbers: fill in after the test run</span>
        </div>
        <div className="lp-stats">{RESULTS.metrics.map((m) => <div className="lp-stat" key={m.label}>
          <h3>{m.label}</h3>
          <div className="now"><Fill v={m.current} /></div>
          <div className="was">Baseline <Fill v={m.baseline} /></div>
        </div>)}</div>
        <div className="lp-results-foot">
          <span>{RESULTS.model} · prompt {RESULTS.currentPrompt} vs {RESULTS.baselinePrompt} · held-out test set, run once</span>
          <Link to="/demo/evaluation" className="lp-link">See the full evaluation<ArrowRight size={14} /></Link>
        </div>
      </Section>

      <Section>
        <div className="lp-head"><div><div className="lp-eyebrow">What changed between versions</div><h2>Small changes, each one measured.</h2></div></div>
        <ul className="lp-changes">
          {CHANGES.map((c) => <li key={c.change}><CircleCheck size={17} /><div><strong>{c.change}</strong> <span>{c.effect.map((part, i) => <Fill key={i} v={part} />)}</span></div></li>)}
          <li className="honest"><CircleAlert size={17} /><div><strong>Still goes wrong:</strong> <span>it flags too many correctly coded charts, and when it gets the level wrong it usually rates the visit too low.</span></div></li>
        </ul>
      </Section>

      <Section>
        <div className="lp-eyebrow">Built with</div>
        <div className="lp-tags">{['Python', 'FastAPI', 'Pydantic', 'pytest', 'uv', 'Qwen3.8 27B on Groq', 'React', 'TypeScript', 'TanStack Start', 'Vite', 'Tailwind CSS'].map((t) => <span key={t}>{t}</span>)}</div>
        <p className="lp-fineprint"><FlaskConical size={13} />All charts are synthetic. Margin is a demo, not for clinical or billing use.</p>
      </Section>

      <Section>
        <div className="lp-about">
          <div className="lp-photo" title="Placeholder: add a photo">Photo<br />placeholder</div>
          <div>
            <div className="lp-eyebrow">About the builder</div>
            <h2>Hi, I'm Hridi Ukani.</h2>
            <p className="lp-body">I'm a computer science graduate who builds AI and full-stack projects. I built Margin to find out what it takes for an AI review tool to be trusted. My answer so far: it should show its evidence, keep the arithmetic in code, and be measured honestly, including where it still falls short.</p>
            <div className="lp-contacts">
              <a className="lp-link" href={LINKS.github}><Github size={15} />GitHub</a>
              <a className="lp-link" href={LINKS.linkedin}><Linkedin size={15} /><span className="lp-fill" title="Placeholder: add your LinkedIn URL">LinkedIn</span></a>
              <a className="lp-link" href={LINKS.email}><Mail size={15} /><span className="lp-fill" title="Placeholder: add your email address">Email</span></a>
            </div>
          </div>
        </div>
      </Section>
    </main>

    <footer className="lp-footer"><div className="lp-wrap">
      <div><Brand /><p style={{ marginTop: 10 }}>All charts are synthetic. Margin is a demo, not for clinical or billing use.<br />© {YEAR} Hridi Ukani</p></div>
      <OpenDemo />
    </div></footer>
  </div>;
}

/** A static picture of the review screen: one flagged finding with its quote highlighted (from synthetic chart syn-0030). */
function ReviewMock() {
  return <div className="lp-mock" role="img" aria-label="The Margin review screen: a synthetic visit note with a highlighted quote, and a flagged finding that a chronic condition was managed but not billed">
    <div className="lp-mock-bar" aria-hidden="true"><i /><i /><i /><span>Margin · syn-0030 · Cough</span></div>
    <div className="lp-mock-body" aria-hidden="true">
      <div className="lp-mock-note">
        <div className="k">Subjective</div>
        <p>Lingering cough with clear sputum for a week. Afebrile. Right knee arthritis pain is stable.</p>
        <div className="k">Assessment and plan</div>
        <p>1. Acute bronchitis, likely viral. Supportive care and OTC dextromethorphan.</p>
        <p>2. <mark>Primary osteoarthritis of right knee, stable.</mark> Continue OTC acetaminophen and quadriceps strengthening.</p>
      </div>
      <div className="lp-mock-review">
        <div><div className="lp-mock-claim"><strong>99213</strong><span>Billed level</span></div>
          <div className="lp-mock-code"><code>J20.9</code>Acute bronchitis, unspecified</div></div>
        <div className="lp-mock-verdict"><CircleAlert size={17} /><div>Flagged for review<small>1 finding needs your attention</small></div></div>
        <div className="lp-mock-finding">
          <div className="top"><span className="type">Chronic condition not billed · M17.11</span><span className="sev"><span className="status-dot" />Medium</span></div>
          <p>Stable osteoarthritis assessed and managed but not billed.</p>
          <blockquote><Quote size={10} /> Primary osteoarthritis of right knee, stable.</blockquote>
          <div className="found"><CircleCheck size={12} />Quote found in the note</div>
        </div>
      </div>
    </div>
  </div>;
}
