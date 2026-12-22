import { useEffect, useRef, useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { ArrowLeft, FileSearch, Landmark, Scale } from 'lucide-react';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';
import { Brand, Theme } from '../components/Navbar';
import AuthForm from '../components/AuthForm';
import { getApiInfo } from '../services/api';

gsap.registerPlugin(useGSAP);

const capabilities = [
  [FileSearch, 'AI-assisted contract intelligence'],
  [Landmark, 'Pakistan-focused legal context'],
  [Scale, 'Evidence-grounded risk assessment'],
];

function Introduction({ register, demo }) {
  const steps = [
    demo
      ? 'Choose an approved demonstration contract'
      : 'Select an authorized, non-confidential contract',
    'Check the text and start your review',
    'Compare risks with the original clauses',
  ];
  return (
    <div className="auth-story">
      <div className="auth-kicker">Legal intelligence for Pakistan</div>
      <h2>
        {register ? (
          <>
            <span>Intelligence for</span> <em>every agreement.</em>
          </>
        ) : (
          <>
            <span>Clarity in every clause.</span>{' '}
            <em>Confidence in every decision.</em>
          </>
        )}
      </h2>
      {register ? (
        <ol>
          {steps.map((step, i) => (
            <li key={i}>
              <b>0{i + 1}</b>
              {step}
            </li>
          ))}
        </ol>
      ) : (
        <ul>
          {capabilities.map(([Icon, text]) => (
            <li key={text}>
              <Icon size={21} strokeWidth={1.6} />
              {text}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function AuthLayout() {
  const { register, notice, clearNotice, authenticate } = useOutletContext();
  const root = useRef(null);
  const [demo, setDemo] = useState(true);
  const [email, setEmail] = useState('');
  const heading = useRef(null);
  const previous = useRef(register);
  useEffect(() => {
    let current = true;
    getApiInfo()
      .then((info) => {
        if (current) setDemo(info.demo_samples !== null);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);
  useEffect(() => {
    if (previous.current !== register) {
      heading.current.focus();
      previous.current = register;
    }
  }, [register]);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(
        '(prefers-reduced-motion: no-preference)',
        () => {
          gsap.from('.auth-engraving', {
            opacity: 0,
            x: 16,
            duration: 0.7,
            ease: 'power2.out',
            clearProps: 'opacity,transform',
          });
        },
        root,
      );
      return () => mm.revert();
    },
    { scope: root },
  );

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(
        '(prefers-reduced-motion: no-preference)',
        () => {
          const timeline = gsap.timeline({
            defaults: {
              duration: 0.46,
              ease: 'power2.out',
              clearProps: 'opacity,transform',
            },
          });
          timeline
            .from(
              '.auth-kicker,.auth-story h2 > *',
              { opacity: 0.12, y: 15, stagger: 0.085 },
              0,
            )
            .from(
              '.auth-story li',
              { opacity: 0.15, y: 10, stagger: 0.08 },
              0.16,
            )
            .from(
              '.auth-form h1,.auth-subtitle',
              { opacity: 0.3, y: 10, stagger: 0.065 },
              0,
            )
            .from(
              '.auth-field,.auth-submit,.auth-switch',
              { opacity: 0.4, y: 9, stagger: 0.065 },
              0.08,
            );
        },
        root,
      );
      return () => mm.revert();
    },
    { scope: root, dependencies: [register], revertOnUpdate: true },
  );

  return (
    <main className="auth" ref={root}>
      <section className="auth-brand">
        <div aria-hidden="true" className="auth-engraving" />
        <Brand />
        <Introduction register={register} demo={demo} />
        <p className="auth-disclaimer">
          LawPulse assists with contract review. It does not provide legal
          advice.
        </p>
      </section>
      <section className="auth-panel" aria-labelledby="auth-title">
        <div className="auth-tools">
          <Link to="/">
            <ArrowLeft size={17} /> Back to home
          </Link>
          <Theme />
        </div>
        <AuthForm
          key={String(register)}
          {...{
            register,
            demo,
            notice,
            clearNotice,
            authenticate,
            email,
            setEmail,
            heading,
          }}
        />
      </section>
    </main>
  );
}
