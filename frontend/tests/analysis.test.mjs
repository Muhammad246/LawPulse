import { after, test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';

const server = await createServer({
  configFile: false,
  plugins: [react()],
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => server.close());
const { Findings } = await server.ssrLoadModule('/src/pages/Analysis.jsx');
const render = (a) => renderToStaticMarkup(createElement(Findings, { a }));

test('legacy reviews retain their single reference and original quotation', () => {
  const html = render({
    summary: 'Legacy summary',
    risk_flags: [{ clause_reference: 'Section 4' }],
    key_clauses: [{ clause_text: 'Legacy text' }],
  });
  assert.match(html, /Reference · Section 4/);
  assert.match(html, /Legacy text/);
  assert.doesNotMatch(html, /Document status/);
});

test('structured findings display evidence, uncertainty and relevant details', () => {
  const html = render({
    document_validation: {
      document_status: 'complete',
      is_contract: true,
      limitations: [],
    },
    contract_details: {
      governing_law: 'English law',
      jurisdiction: 'Karachi',
      expiry_date: null,
    },
    parties: [{ name: 'Atlas', obligations: ['Pay Birch'] }],
    key_clauses: [
      {
        clause_id: 'C001',
        clause_number: '2.',
        clause_text: '2. Birch may terminate.',
      },
    ],
    risk_flags: [
      {
        risk_id: 'R001',
        risk_category: 'termination',
        risk_level: 'medium',
        clause_reference: '2.',
        clause_references: ['C001'],
        supporting_text: 'Birch may terminate.',
        legal_basis: 'Possible legal concern',
        legal_reference_status: 'unverified',
        severity_reason: 'Short notice',
        potential_consequences: 'Service disruption',
      },
    ],
    missing_protections: [{ title: 'Transition plan' }],
    analysis_limitations: ['No schedules supplied'],
    disclaimer: 'Consult counsel.',
  });
  for (const text of [
    'English law',
    'Karachi',
    'Pay Birch',
    'C001 (2.)',
    '<blockquote>Birch may terminate.',
    'Legal basis (unverified)',
    'Short notice',
    'Service disruption',
    'Transition plan',
    'No schedules supplied',
    'Consult counsel.',
  ])
    assert.ok(html.includes(text), text);
  assert.doesNotMatch(html, /Expiry date|Reference · 2\./);
});

test('unusable text is not presented as a clean contract', () => {
  const html = render({
    document_validation: {
      document_status: 'non_contract',
      is_contract: false,
      limitations: ['No agreement identified'],
    },
    overall_risk_level: 'undetermined',
  });
  assert.match(html, /undetermined/);
  assert.match(html, /No agreement identified/);
  assert.doesNotMatch(html, /No flags returned|Key clauses/);
});

test('upload and analysis errors preserve safe API details and handle browser timeouts', async () => {
  const { extractErrorMessage } = await server.ssrLoadModule('/src/services/api.js');
  for (const detail of [
    'Encrypted PDFs are not supported.',
    'Please sign in to continue.',
    'AI provider unavailable. No review was saved. Try again later.',
    'Database could not confirm the review was saved. Check history before retrying.',
  ]) {
    assert.equal(extractErrorMessage({ response: { data: { detail } } }), detail);
  }
  assert.match(
    extractErrorMessage({
      code: 'ECONNABORTED',
      config: { url: '/analysis/analyse/test' },
    }),
    /timed out.*history/,
  );
  assert.doesNotMatch(
    extractErrorMessage({ response: { data: { detail: [{ input: 'private' }] } } }),
    /private/,
  );
});

test('analysis uses a bounded timeout beyond the advertised server deadline', async () => {
  const { default: api, analyzeContract } = await server.ssrLoadModule('/src/services/api.js');
  const previous = api.defaults.adapter;
  const requests = [];
  try {
    api.defaults.adapter = async (config) => {
      requests.push(config);
      return { config, status: 200, data: {} };
    };
    for (const seconds of [155, 215, undefined]) {
      await analyzeContract('synthetic', 'groq', seconds);
    }
    assert.deepEqual(requests.map((req) => req.timeout), [185000, 245000, 245000]);
    assert.ok(requests.every((req) => !req.signal));
  } finally {
    api.defaults.adapter = previous;
  }
});

test('each review sends the selected provider with matching consent', async () => {
  const { default: api, analyzeContract } = await server.ssrLoadModule('/src/services/api.js');
  const previous = api.defaults.adapter;
  const sent = [];
  try {
    api.defaults.adapter = async (config) => {
      sent.push([config.params.provider, config.headers.get('X-AI-Consent')]);
      return { config, status: 200, data: {} };
    };
    await analyzeContract('test', 'groq', 155);
    await analyzeContract('test', 'gemini', 155);
    await assert.rejects(analyzeContract('test', 'other', 155));
    assert.deepEqual(sent, [['groq', 'confirmed:groq'], ['gemini', 'confirmed:gemini']]);
  } finally {
    api.defaults.adapter = previous;
  }
});

test('each contract row exposes a named delete action beside review', async () => {
  const { MemoryRouter } = await import('react-router-dom');
  const { default: ContractTable } = await server.ssrLoadModule('/src/components/ContractTable.jsx');
  const html = renderToStaticMarkup(createElement(MemoryRouter, null,
    createElement(ContractTable, {
      contracts: [{ id: 'a', original_name: 'Fictional.pdf' }, { id: 'b', filename: 'Other.txt' }],
      latest: {},
      onDeleted: () => {},
    }),
  ));
  assert.match(html, /aria-label="Delete contract Fictional.pdf"/);
  assert.match(html, /aria-label="Delete contract Other.txt"/);
  assert.match(html, /href="\/analysis\/a"/);
});

test('successful logout replaces the current route with home, including in other tabs', async () => {
  const { default: api, signOut, handleSessionChange } = await server.ssrLoadModule('/src/services/api.js');
  const previous = api.defaults.adapter;
  const routes = [];
  let event;
  globalThis.window = {
    location: { replace: (path) => routes.push(path) },
    localStorage: { setItem: (key, newValue) => { event = { key, newValue }; } },
  };
  try {
    api.defaults.adapter = async (config) => {
      assert.equal(config.url, '/auth/logout');
      assert.equal(config.method, 'post');
      return { config, status: 200, data: {} };
    };
    await signOut();
    assert.deepEqual(routes, ['/']);
    handleSessionChange(event, () => assert.fail('logout should not trigger login'));
    assert.deepEqual(routes, ['/', '/']);
    window.localStorage.setItem = () => { throw new Error('Storage disabled'); };
    await signOut();
    assert.deepEqual(routes, ['/', '/', '/']);
    api.defaults.adapter = async () => { throw new Error('Offline'); };
    await assert.rejects(signOut(), /Offline/);
    assert.equal(routes.length, 3);
  } finally {
    api.defaults.adapter = previous;
    delete globalThis.window;
  }
});
