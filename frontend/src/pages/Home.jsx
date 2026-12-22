import { Link } from 'react-router-dom';
import {
  ArrowRight,
  ArrowDown,
  BookOpen,
  Scale,
  TriangleAlert,
  PanelLeft,
  ScanText,
  Landmark,
} from 'lucide-react';
import Navbar, { Brand } from '../components/Navbar';
import { RiskBadge } from '../components/RiskBadge';
import { useLandingMotion } from './useLandingMotion';

function Preview() {
  return (
    <figure className="preview">
      <figcaption className="bar">
        <span className="row">
          <PanelLeft /> <span>Contract review /</span>{' '}
          <strong>Services Agreement.pdf</strong>
        </span>
        <small>Illustrative preview</small>
      </figcaption>
      <div className="sample">
        <article>
          <small>Contract document</small>
          <h3>Services Agreement</h3>
          <p>
            This Services Agreement is entered into between the Client and the
            Service Provider, together referred to as the Parties.
          </p>
          <b>4.2 &nbsp; Termination</b>
          <p>
            <mark>
              The Client may terminate this Agreement at any time without prior
              written notice
            </mark>{' '}
            to the Service Provider.
          </p>
        </article>
        <section>
          <h3>
            <Scale /> Legal findings
          </h3>
          <div className="finding">
            <div className="bar">
              <strong>
                <TriangleAlert /> Termination without notice
              </strong>
              <RiskBadge level="high" />
            </div>
            <p>
              Clause 4.2 allows the client to end the agreement immediately,
              leaving the provider little time to adjust.
            </p>
            <b>Recommendation</b>
            <p>Consider a mutual written notice period.</p>
          </div>
        </section>
      </div>
    </figure>
  );
}

const features = [
  [
    ScanText,
    'Executive summaries',
    'Understand the purpose of a contract and the obligations it creates.',
  ],
  [
    BookOpen,
    'Clause review',
    'Read key terms and their explanations alongside the extracted document.',
  ],
  [
    TriangleAlert,
    'Risk assessment',
    'Prioritize flagged provisions by severity and review suggested changes.',
  ],
];
const steps = [
  ['Upload a contract', 'Choose an approved sample or a file allowed by your workspace.'],
  [
    'Run analysis',
    'Review the extracted text and start an AI-assisted review.',
  ],
  [
    'Evaluate findings',
    'Check the findings against the original and revisit past reviews in your workspace.',
  ],
];
export default function Home() {
  const page = useLandingMotion();
  return (
    <div ref={page} className="public-page">
      <Navbar />
      <main className="landing">
        <div className="hero">
          <div className="eyebrow">Legal intelligence for Pakistan</div>
          <h1>
            <span>Clarity in every clause.</span>{' '}
            <em>Confidence in every decision.</em>
          </h1>
          <p>
            Review contracts, identify legal risks and understand your
            obligations with AI-assisted analysis tailored to Pakistani law.
          </p>
          <div className="row">
            <Link className="btn" to="/upload">
              Analyze a Contract <ArrowRight />
            </Link>
            <a className="btn secondary" href="#features">
              Explore Platform <ArrowDown />
            </a>
          </div>
        </div>
        <Preview />
        <div className="wrap">
          <section className="band" id="features">
            <small>Platform capabilities</small>
            <h2>From contract language to practical decisions</h2>
            <div className="three">
              {features.map(([Icon, title, copy]) => (
                <div key={title}>
                  <Icon />
                  <h3>{title}</h3>
                  <p>{copy}</p>
                </div>
              ))}
            </div>
          </section>
          <section className="band" id="how-it-works">
            <small>How it works</small>
            <h2>Contract review in three steps</h2>
            <div className="three">
              {steps.map(([title, copy], i) => (
                <div key={title}>
                  <small>0{i + 1}</small>
                  <h3>{title}</h3>
                  <p>{copy}</p>
                </div>
              ))}
            </div>
          </section>
          <section className="band" id="context">
            <Landmark />
            <h2>Review in the context of Pakistani law</h2>
            <p>
              Use LawPulse to examine payment terms, termination rights and
              dispute resolution clauses in Pakistani contracts. Check how each
              provision applies to the parties and their circumstances with
              qualified local counsel.
            </p>
            <p>
              <strong>Responsible AI use.</strong> AI-generated findings may
              contain mistakes or omissions. Verify them against the original
              contract and applicable law. LawPulse does not provide legal
              advice.
            </p>
          </section>
        </div>
      </main>
      <footer className="wrap bar">
        <Brand />
        <Link to="/contracts">Contracts</Link>
        <Link to="/history">Review history</Link>
      </footer>
    </div>
  );
}
