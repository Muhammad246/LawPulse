import { useEffect, useRef, useState } from 'react';
import DeleteContract from '../components/DeleteContract';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Metadata } from '../components/ContractTable';
import DashboardLayout from '../layouts/DashboardLayout';
import { RiskBadge, StatusBadge } from '../components/RiskBadge';
import { nameOf, formatDate } from '../services/records';
import {
  analyzeContract,
  extractErrorMessage,
  getAnalysisProviders,
  getAnalysisById,
  getContractAnalyses,
  getContractById,
  getContracts,
} from '../services/api';

export default function Analysis() {
  const { contractId } = useParams();
  const [params] = useSearchParams();
  return <Review key={contractId + params.toString()} />;
}
function Review() {
  const navigate = useNavigate();
  const [deleting, setDeleting] = useState(false);
  const { contractId } = useParams();
  const [searchParams] = useSearchParams();
  const requestedAnalysisId = searchParams.get('analysisId');

  const [contractsList, setContractsList] = useState([]);
  const [contract, setContract] = useState(null);
  const [analyses, setAnalyses] = useState([]);
  const [activeAnalysis, setActiveAnalysis] = useState(null);

  const [loading, setLoading] = useState(true);
  const pending = useRef(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState('');

  const [checking, setChecking] = useState(true);
  const [options, setOptions] = useState([]);
  const [provider, selectProvider] = useState('');
  const [deadline, setDeadline] = useState();
  useEffect(() => {
    if (!contractId) return;
    let current = true;
    getAnalysisProviders()
      .then((data) => {
        if (!current) return;
        const available = data.providers.filter((id) => ['groq', 'gemini'].includes(id));
        setOptions(available);
        setDeadline(data.analysis_timeout_seconds);
        if (available.includes(data.default)) selectProvider(data.default);
      })
      .catch(() => {
        if (current) setError('Could not load AI providers. Refresh to try again.');
      })
      .finally(() => {
        if (current) setChecking(false);
      });
    return () => { current = false; };
  }, [contractId]);
  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError('');
      try {
        if (!contractId) {
          const all = await getContracts();
          setContractsList(all);
          setContract(null);
          setActiveAnalysis(null);
          setLoading(false);
          return;
        }

        const [contractData, historyRes] = await Promise.all([
          getContractById(contractId),
          getContractAnalyses(contractId),
        ]);
        setContract(contractData);
        const list = historyRes.analyses || [];
        setAnalyses(list);

        if (requestedAnalysisId) {
          const match = list.find((a) => a.id === requestedAnalysisId);
          if (match) {
            setActiveAnalysis(match);
          } else {
            const specific = await getAnalysisById(requestedAnalysisId);
            if (specific.contract_id !== contractId) {
              setError('This analysis belongs to another contract.');
              return;
            }
            setActiveAnalysis(specific);
          }
        } else {
          setActiveAnalysis(list[0] || null);
        }
      } catch (err) {
        setError(extractErrorMessage(err));
      } finally {
        setLoading(false);
      }
    };

    load();
  }, [contractId, requestedAnalysisId]);

  const handleRunAnalysis = async () => {
    if (!contractId || pending.current) return;
    pending.current = true;
    setError('');
    try {
      if (!options.includes(provider)) {
        setError('Cannot verify the AI provider. Refresh before continuing.');
        return;
      }
      const name = provider === 'groq' ? 'Groq' : 'Google Gemini';
      if (!window.confirm(
        `Send extracted text to ${name} for AI review? The provider may retain or review content. Only authorize fictional documents without personal, confidential or sensitive information.`,
      )) return;
      setAnalyzing(true);
      const res = await analyzeContract(contractId, provider, deadline);
      const newAnalysis = res.analysis;
      setActiveAnalysis(newAnalysis);
      setAnalyses((prev) => [newAnalysis, ...prev]);
      setContract((prev) => (prev ? { ...prev, status: 'analyzed' } : prev));
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      pending.current = false;
      setAnalyzing(false);
    }
  };
  const a = activeAnalysis;
  return (
    <DashboardLayout title="Analysis">
      {error && <div role="alert">{error}</div>}
      {loading ? (
        <p className="skeleton" role="status">
          Loading contract details…
        </p>
      ) : !contractId ? (
        <div className="card">
          <h2>Select a contract</h2>
          {contractsList.map((c) => (
            <div className="entry" key={c.id}>
              <Link to={'/analysis/' + c.id}>{nameOf(c)}</Link>
              <StatusBadge status={c.status} />
            </div>
          ))}
          {!contractsList.length &&
            !error &&
            'Open Upload to choose a document allowed by your workspace.'}
        </div>
      ) : (
        contract && (
          <>
            <div className="card bar">
              <div>
                <strong>{nameOf(contract)}</strong>
                <Metadata contract={contract} />
                <StatusBadge
                  status={analyzing ? 'analyzing' : contract.status}
                />
              </div>
              {analyses.length > 1 && (
                <select
                  disabled={checking || analyzing}
                  aria-label="Analysis version"
                  value={a?.id || ''}
                  onChange={(e) =>
                    setActiveAnalysis(
                      analyses.find((item) => item.id === e.target.value),
                    )
                  }
                >
                  {analyses.map((item, i) => (
                    <option key={item.id} value={item.id}>
                      Review {analyses.length - i} ·{' '}
                      {formatDate(item.analysis_date)}
                    </option>
                  ))}
                </select>
              )}
              <label>
                AI provider{' '}
                <select
                  value={provider}
                  disabled={checking || analyzing || !options.length}
                  onChange={(event) => {
                    selectProvider(event.target.value);
                    setError('');
                  }}
                >
                  {!provider && <option value="" disabled>Select provider</option>}
                  {options.map((id) => (
                    <option key={id} value={id}>
                      {id === 'groq' ? 'Groq' : 'Google Gemini'}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="btn"
                disabled={checking || analyzing || deleting || !provider}
                onClick={handleRunAnalysis}
              >
                {checking ? 'Checking provider…' : analyzing ? 'Analyzing…' : a ? 'Run again' : 'Run analysis'}
              </button>
              <DeleteContract
                contract={contract}
                disabled={analyzing}
                onBusy={setDeleting}
                onDeleted={() => navigate('/contracts', { replace: true })}
              />
            </div>
            {!a && contract.extraction_limitations?.length > 0 && (
              <p className="notice">
                {contract.extraction_limitations.join(' ')}
              </p>
            )}
            {a &&
              !a.document_validation &&
              contract.text_content?.length > 15000 && (
                <p className="notice">
                  Analysis covers only the first 15,000 characters. Review the
                  remaining text manually.
                </p>
              )}
            <div className="split">
              <section
                className="card"
                tabIndex={0}
                aria-label="Extracted contract"
              >
                <small>Extracted contract</small>
                <pre dir="auto">
                  {contract.text_content || 'Extracted text unavailable.'}
                </pre>
              </section>
              <section
                className="card"
                tabIndex={0}
                aria-label="Legal findings"
              >
                <small>Legal findings</small>
                {analyzing ? (
                  <p className="skeleton" role="status">
                    Reviewing the contract. Please keep this page open…
                  </p>
                ) : a ? (
                  <Findings key={a.id} a={a} />
                ) : (
                  <p>
                    Run analysis to review key clauses, risks and
                    recommendations.
                  </p>
                )}
              </section>
            </div>
          </>
        )
      )}
    </DashboardLayout>
  );
}

export function Findings({ a }) {
  const validation = a.document_validation;
  const limitations = [
    ...new Set([
      ...(validation?.limitations || []),
      ...(a.analysis_limitations || []),
    ]),
  ];
  const details = Object.entries(a.contract_details || {}).filter(
    ([, value]) => value != null,
  );
  const unavailable = ['non_contract', 'insufficient'].includes(
    validation?.document_status,
  );
  const clauses = a.key_clauses || [],
    risks = a.risk_flags || [];
  return (
    <>
      <p role="status">
        {[a.contract_type, formatDate(a.analysis_date)]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <RiskBadge level={a.overall_risk_level} />
      {a.overall_risk_reason && <p>{a.overall_risk_reason}</p>}
      {validation && (
        <p>
          Document status · {validation.document_status.replaceAll('_', ' ')}
          {typeof validation.is_contract === 'boolean' &&
            (validation.is_contract ? ' · Contract' : ' · Not a contract')}
        </p>
      )}
      {limitations.length > 0 && (
        <div className="notice">
          <b>Review limitations</b>
          <ul>
            {limitations.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      <p>
        AI-assisted review. Verify findings against the original. This is not
        legal advice. References may be unverified. Incomplete documents limit
        reliability. Have a qualified Pakistani legal professional interpret
        material risks before making decisions.
      </p>
      {a.disclaimer && <p>{a.disclaimer}</p>}
      <h2>Executive summary</h2>
      <p>{a.summary || 'No summary provided.'}</p>
      {!unavailable && (
        <>
          {details.length > 0 && (
            <details>
              <summary>Contract details</summary>
              {details.map(([key, value]) => (
                <p key={key}>
                  <b>
                    {key[0].toUpperCase() + key.slice(1).replaceAll('_', ' ')}
                  </b>{' '}
                  · {value}
                </p>
              ))}
            </details>
          )}
          {!!a.parties?.length && (
            <details>
              <summary>Parties and obligations ({a.parties.length})</summary>
              {a.parties.map((party, i) => (
                <div className="finding" key={i}>
                  <strong>
                    {[party.name, party.role].filter(Boolean).join(' · ') ||
                      'Name and role not specified'}
                  </strong>
                  {party.obligations?.map((item, j) => (
                    <p key={j}>{item}</p>
                  ))}
                </div>
              ))}
            </details>
          )}
          <details open>
            <summary>Risk assessment ({risks.length})</summary>
            {['critical', 'high', 'medium', 'low'].map((level) => {
              const count = risks.filter((r) => r.risk_level === level).length;
              return count ? (
                <span key={level}>
                  {count} <RiskBadge level={level} />{' '}
                </span>
              ) : null;
            })}
            {!risks.length && 'No flags returned.'}
            {risks.map((r, i) => (
              <div className="finding" key={i}>
                <div className="bar">
                  <strong>
                    {r.risk_id && r.risk_id + ' · '}
                    {r.risk_title}
                  </strong>
                  <RiskBadge level={r.risk_level} />
                </div>
                {!r.clause_references?.length && r.clause_reference && (
                  <p>Reference · {r.clause_reference}</p>
                )}
                {r.risk_category && (
                  <p>Category · {r.risk_category.replaceAll('_', ' ')}</p>
                )}
                {!!r.affected_parties?.length && (
                  <p>Affected parties · {r.affected_parties.join(', ')}</p>
                )}
                {!!r.clause_references?.length && (
                  <p>
                    References ·{' '}
                    {r.clause_references
                      .map((id) => {
                        const number = clauses.find(
                          (c) => c.clause_id === id,
                        )?.clause_number;
                        return number ? id + ' (' + number + ')' : id;
                      })
                      .join(', ')}
                  </p>
                )}
                {r.supporting_text && (
                  <blockquote>{r.supporting_text}</blockquote>
                )}
                <p>{r.description}</p>
                {r.severity_reason && (
                  <p>
                    <b>Severity rationale</b> · {r.severity_reason}
                  </p>
                )}
                {r.potential_consequences && (
                  <p>
                    <b>Potential consequences</b> · {r.potential_consequences}
                  </p>
                )}
                {r.legal_basis && (
                  <p>
                    <b>
                      Legal basis ({r.legal_reference_status || 'unverified'})
                    </b>{' '}
                    · {r.legal_basis}
                  </p>
                )}
                {r.requires_legal_review && (
                  <p className="notice">Legal review recommended</p>
                )}
                {r.recommendation && (
                  <>
                    <b>Recommendation</b>
                    <p>{r.recommendation}</p>
                  </>
                )}
              </div>
            ))}
          </details>
          <details open>
            <summary>
              Key clauses ({clauses.length}) ·{' '}
              {clauses.filter((c) => c.is_standard === false).length} unusual
            </summary>
            {!clauses.length && 'No clauses returned.'}
            {clauses.map((c, i) => (
              <div className="finding" key={i}>
                <strong>
                  {[c.clause_id, c.clause_number, c.clause_title]
                    .filter(Boolean)
                    .join(' · ')}
                </strong>{' '}
                {typeof c.is_standard === 'boolean' &&
                  (c.is_standard ? '· Standard' : '· Unusual')}
                {c.clause_text && <blockquote>{c.clause_text}</blockquote>}
                <p>{c.explanation}</p>
                {!!c.affected_parties?.length && (
                  <p>Affected parties · {c.affected_parties.join(', ')}</p>
                )}
              </div>
            ))}
          </details>
          {!!a.missing_protections?.length && (
            <details open>
              <summary>Potential missing protections</summary>
              {a.missing_protections.map((item, i) => (
                <div className="finding" key={i}>
                  <strong>{item.title}</strong>
                  <p>Importance · {item.importance}</p>
                  <p>{item.explanation}</p>
                  <b>Recommendation</b>
                  <p>{item.recommendation}</p>
                </div>
              ))}
            </details>
          )}
          <details open>
            <summary>Recommendations</summary>
            {a.recommendations?.length ? (
              <ol>
                {a.recommendations.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ol>
            ) : (
              'No recommendations returned.'
            )}
          </details>
        </>
      )}
    </>
  );
}
