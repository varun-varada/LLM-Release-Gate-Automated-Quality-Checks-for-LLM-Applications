import {
  Activity, ArrowLeft, ArrowRight, ArrowUpRight, CheckCircle2, ChevronRight, CircleAlert,
  CircleX, Clock3, Database, DollarSign, FlaskConical, GitPullRequest, LayoutDashboard,
  Layers3, ListFilter, Moon, Search, ShieldCheck, Sun, Target,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { useResource, type Dataset, type DatasetDetail, type Decision, type MetricKey, type Run, type RunCase, type RunDetail } from './api'
import { Badge, Button, Card } from './components/ui'

const TrendChart = lazy(() => import('./TrendChart'))

const DECISIONS = {
  PASS: { label: 'Passed', style: 'success', Icon: CheckCircle2 },
  FAIL: { label: 'Failed', style: 'danger', Icon: CircleX },
  INCOMPLETE: { label: 'Incomplete', style: 'warning', Icon: CircleAlert },
  UNGATED: { label: 'Ungated', style: 'muted', Icon: CircleAlert },
}

const METRICS = [
  { key: 'sales_lead_recall', label: 'Sales-lead recall', Icon: Target },
  { key: 'field_accuracy', label: 'Field accuracy', Icon: Activity },
  { key: 'p95_latency_ms', label: 'p95 latency', Icon: Clock3 },
  { key: 'cost_usd', label: 'Run cost', Icon: DollarSign },
] as const

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const percent = (value: number) => `${(value * 100).toFixed(1)}%`
const human = (value: string) => value.replaceAll('_', ' ')
const runPath = (id: number) => `/runs/${id}`
const casePath = (id: number, caseId: string) => `${runPath(id)}/cases/${encodeURIComponent(caseId)}`
const datasetPath = (version: string) => `/datasets/${encodeURIComponent(version)}`

function Status({ decision }: { decision: Decision }) {
  const { label, style, Icon } = DECISIONS[decision]
  return <Badge className={`status ${style}`}><Icon size={13} />{label}</Badge>
}

function PageHeading({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <header className="page-heading">
    <div><h1>{title}</h1><p>{children}</p></div>
    {action}
  </header>
}

function Feedback({ type, message, retry }: { type: 'loading' | 'error' | 'empty'; message?: string; retry?: () => void }) {
  if (type === 'loading') {
    return <Card className="feedback loading" role="status">
      <span className="skeleton" /><span className="skeleton" /><span className="skeleton" />
      <span className="sr-only">Loading history</span>
    </Card>
  }
  return <Card className="feedback" role={type === 'error' ? 'alert' : undefined}>
    {type === 'error' ? <CircleAlert size={22} /> : <Database size={22} />}
    <strong>{type === 'error' ? 'Couldn’t load this view' : 'No results'}</strong>
    <p>{message}</p>
    {retry && <Button onClick={retry}>Try again</Button>}
  </Card>
}

function metricValue(key: MetricKey, value: number | null | undefined) {
  if (value == null) return 'Pending'
  if (key === 'p95_latency_ms') return `${value.toFixed(2)} ms`
  if (key === 'cost_usd') return `$${value.toFixed(4)}`
  return percent(value)
}

function Metrics({ run }: { run: Run }) {
  return <section className="metric-grid" aria-label="Run metrics">
    {METRICS.map(({ key, label, Icon }) => {
      const metric = run.metrics[key]
      const drop = metric?.drop_pp
      return <Card className="metric-card" key={key}>
        <div className="metric-label"><Icon size={16} />{label}</div>
        <strong className={metric?.candidate == null ? 'pending-value' : ''}>{metricValue(key, metric?.candidate)}</strong>
        <small>{drop != null
          ? <><span className={drop > 0 ? 'text-danger' : ''}>{drop === 0 ? '0.0' : (-drop).toFixed(1)} pp</span> vs baseline</>
          : metric?.baseline != null ? `Baseline ${metricValue(key, metric.baseline)}`
            : metric?.candidate != null ? 'Baseline pending' : 'No recorded measurement'}</small>
      </Card>
    })}
  </section>
}

function Trend({ runs }: { runs: Run[] }) {
  const data = [...runs].reverse().map(run => ({
    name: `#${run.id}`,
    recall: run.metrics.sales_lead_recall?.candidate == null ? null : run.metrics.sales_lead_recall.candidate * 100,
    fields: run.metrics.field_accuracy?.candidate == null ? null : run.metrics.field_accuracy.candidate * 100,
  }))
  return <Card className="trend-card">
    <div className="section-head"><div><h2>Quality trend</h2><p>Recorded fake-target runs</p></div>
      <Badge className="neutral">{data.length} runs</Badge></div>
    <div className="chart-legend">
      <span><i className="legend-recall" />Sales-lead recall</span>
      <span><i className="legend-fields" />Field accuracy</span>
    </div>
    {data.some(row => row.recall != null || row.fields != null)
      ? <div className="chart" aria-label="Sales-lead recall and field accuracy by run">
        <Suspense fallback={<p className="chart-empty" role="status">Loading quality trend</p>}><TrendChart data={data} /></Suspense>
      </div> : <p className="chart-empty">Quality measurements are pending.</p>}
  </Card>
}

function RunTable({ runs }: { runs: Run[] }) {
  return <div className="table-wrap" tabIndex={0} aria-label="Recorded runs">
    <table>
      <thead><tr><th>Run</th><th>Decision</th><th>Dataset</th><th>Regressions</th><th>Recorded</th><th><span className="sr-only">Open run</span></th></tr></thead>
      <tbody>{runs.map(run => <tr key={run.id}>
        <td><Link className="table-link" to={runPath(run.id)}>Run #{run.id}</Link><small>{run.model}</small></td>
        <td><Status decision={run.decision} /></td><td><Link className="mono quiet-link" to={datasetPath(run.dataset_version)}>{run.dataset_version}</Link></td>
        <td className="mono">{run.regression_count}</td><td className="muted-text">{dateTime.format(new Date(run.recorded_at))}</td>
        <td><Link className="arrow-link" aria-label={`Open run ${run.id}`} to={runPath(run.id)}><ChevronRight size={17} /></Link></td>
      </tr>)}</tbody>
    </table>
  </div>
}

function Overview() {
  const { state, retry } = useResource<Run[]>('/api/runs')
  const latest = state.status === 'ready' ? state.data[0] : undefined
  return <>
    <PageHeading title="Overview" action={latest && <Button asChild variant="primary"><Link to={runPath(latest.id)}>View latest run <ArrowUpRight size={16} /></Link></Button>}>
      Release decisions and evaluation history for TriageFlow.
    </PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} />
      : !latest ? <Feedback type="empty" message="Demo runs will appear here once recorded." /> : <>
        <Card className="latest-panel">
          <div className="latest-icon"><ShieldCheck size={26} /></div>
          <div className="latest-copy"><div><h2>Latest gate decision</h2><Status decision={latest.decision} /></div>
            <p>Run <Link className="quiet-link mono" to={runPath(latest.id)}>#{latest.id}</Link> <span aria-hidden="true">·</span> {latest.dataset_version} <span aria-hidden="true">·</span> {latest.case_count} cases</p>
          </div>
          <span className="latest-time"><Clock3 size={15} />{dateTime.format(new Date(latest.recorded_at))}</span>
        </Card>
        <Metrics run={latest} />
        <Trend runs={state.data} />
        <Card className="list-card">
          <div className="section-head"><div><h2>Recent runs</h2><p>Decisions recorded in PostgreSQL</p></div><Button asChild variant="ghost"><Link to="/runs">All runs <ArrowRight size={15} /></Link></Button></div>
          <RunTable runs={state.data.slice(0, 6)} />
        </Card>
      </>}
  </>
}

function Runs() {
  const { state, retry } = useResource<Run[]>('/api/runs')
  return <>
    <PageHeading title="Runs">Inspect the decision and case-level results for each recorded run.</PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} />
      : state.data.length ? <Card className="list-card"><RunTable runs={state.data} /></Card>
        : <Feedback type="empty" message="No runs have been recorded yet." />}
  </>
}

function failures(row: RunCase): string[] {
  if (!row.scores) return [human(row.error_code || row.status)]
  return [
    ...(!row.scores.schema_valid ? ['Schema'] : []),
    ...(!row.scores.category_match ? ['Category'] : []),
    ...Object.entries(row.scores.field_matches).filter(([, match]) => !match).map(([key]) => human(key)),
  ]
}

function RunDetailScreen() {
  const { runId = '' } = useParams()
  const { state, retry } = useResource<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const run = state.status === 'ready' ? state.data : undefined
  const regressions = new Set(run?.report.gate?.regressions?.map(row => row.id))
  const shown = run?.report.cases.filter(row => (
    (filter === 'all' || (filter === 'regressed' && regressions.has(row.id)) || (filter === 'failed' && failures(row).length > 0))
    && `${row.id} ${row.tags?.join(' ') || ''}`.toLowerCase().includes(search.trim().toLowerCase())
  )) ?? []
  return <>
    <Link className="back-link" to="/runs"><ArrowLeft size={16} /> Runs</Link>
    <PageHeading title={`Run #${runId}`} action={run && <Status decision={run.decision} />}>
      {run ? <>{run.model} <span aria-hidden="true">·</span> {dateTime.format(new Date(run.recorded_at))}</> : 'Gate decision and case results.'}
    </PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} /> : run && <>
      <Card className="decision-card">
        <div className="section-head"><div><h2>Gate decision</h2><p><Link to={datasetPath(run.dataset_version)} className="quiet-link mono">{run.dataset_version}</Link> · {run.case_count}/{run.expected_case_count} cases · {run.scorer_version}</p></div></div>
        <ul className="decision-rules">
          {run.report.gate?.blocking_rules?.map((rule, index) => <li className="text-danger" key={index}><CircleX size={16} />{rule}</li>)}
          {run.report.gate?.warnings?.map((rule, index) => <li className="text-warning" key={index}><CircleAlert size={16} />{rule}</li>)}
          {run.decision === 'PASS' && <li className="text-success"><CheckCircle2 size={16} />All blocking rules passed.</li>}
          {run.decision === 'UNGATED' && <li><CircleAlert size={16} />No gate comparison was recorded.</li>}
        </ul>
      </Card>
      <Metrics run={run} />
      <Card className="list-card">
        <div className="section-head"><div><h2>Case results</h2><p>{shown.length} of {run.case_count} cases</p></div>
          <div className="filters"><label className="search"><Search size={16} /><input aria-label="Search cases" placeholder="Search cases" value={search} onChange={event => setSearch(event.target.value)} /></label>
            <label className="select-control"><ListFilter size={16} /><select aria-label="Filter case results" value={filter} onChange={event => setFilter(event.target.value)}>
              <option value="all">All results</option><option value="regressed">Regressions</option><option value="failed">Failed checks</option>
            </select></label></div>
        </div>
        {shown.length ? <div className="table-wrap" tabIndex={0} aria-label="Case results"><table>
          <thead><tr><th>Case</th><th>Outcome</th><th>Failed checks</th><th>Tags</th><th><span className="sr-only">Compare case</span></th></tr></thead>
          <tbody>{shown.map(row => {
            const checks = failures(row)
            return <tr key={row.id}><td><Link className="table-link mono" to={casePath(run.id, row.id)}>{row.id}</Link>{row.critical && <small className="text-warning">Critical case</small>}</td>
              <td><Status decision={row.scores ? checks.length ? 'FAIL' : 'PASS' : 'INCOMPLETE'} /></td><td>{checks.length ? checks.join(', ') : '—'}</td>
              <td><div className="tags">{row.tags?.map(tag => <Badge className="neutral" key={tag}>{human(tag)}</Badge>)}</div></td>
              <td><Link className="arrow-link" to={casePath(run.id, row.id)} aria-label={`Compare ${row.id}`}><ChevronRight size={17} /></Link></td></tr>
          })}</tbody>
        </table></div> : <div className="inline-empty">No cases match the current filters.</div>}
      </Card>
    </>}
  </>
}

function flatOutput(value: unknown): Record<string, unknown> {
  if (value == null || typeof value !== 'object' || Array.isArray(value)) return { output: value }
  const { fields, ...top } = value as Record<string, unknown>
  if (fields == null || typeof fields !== 'object' || Array.isArray(fields)) return { ...top, ...(fields !== undefined ? { fields } : {}) }
  return { ...top, ...Object.fromEntries(Object.entries(fields).map(([key, item]) => [`fields.${key}`, item])) }
}

const display = (value: unknown) => value === undefined ? 'Pending' : typeof value === 'string' ? value : JSON.stringify(value)

function Comparison() {
  const { runId = '', caseId = '' } = useParams()
  const { state, retry } = useResource<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`)
  const run = state.status === 'ready' ? state.data : undefined
  const row = run?.report.cases.find(item => item.id === caseId)
  const baseline = run?.baseline_outputs[caseId]
  const before = baseline === undefined ? {} : flatOutput(baseline)
  const after = row?.output == null ? {} : flatOutput(row.output)
  const keys = Array.from(new Set([...Object.keys(before), ...Object.keys(after)]))
  const regression = run?.report.gate?.regressions?.find(item => item.id === caseId)
  const comparable = baseline !== undefined && row?.output != null
  const changes = keys.filter(key => comparable && display(before[key]) !== display(after[key]))
  return <>
    <Link className="back-link" to={`/runs/${runId}`}><ArrowLeft size={16} /> Run #{runId}</Link>
    <PageHeading title={caseId || 'Case comparison'} action={row?.critical ? <Badge className="status warning"><CircleAlert size={14} />Critical case</Badge> : undefined}>
      Compare the approved baseline with the recorded candidate output.
    </PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} /> :
      !row ? <Feedback type="empty" message="This run has no result for the requested case." /> : <>
        <div className="comparison-notice"><Badge className={regression ? 'status danger' : 'neutral'}>
          {regression ? 'Regression recorded' : 'No regression recorded'}</Badge><span>{comparable ? changes.length + (changes.length === 1 ? ' changed field' : ' changed fields') : 'Comparison pending'}</span></div>
        {regression && <p className="diff-checks">Regressed checks: {regression.checks.map(human).join(', ')}</p>}
        <Card className="comparison-card">
          <div className="output-head"><div><h2>Baseline output</h2><p>Approved reference</p></div><div><h2>Candidate output</h2><p>Run #{runId}</p></div></div>
          {keys.length ? keys.map(key => <div className={`output-row ${changes.includes(key) ? 'changed' : ''}`} key={key}>
            <div><span className="output-key">{key}</span><pre>{display(before[key])}</pre></div>
            <div><span className="output-key">{key}{changes.includes(key) && <Badge className="changed-tag">Changed</Badge>}</span><pre>{display(after[key])}</pre></div>
          </div>) : <div className="inline-empty">Output comparisons are pending.</div>}
        </Card>
      </>}
  </>
}

function Datasets() {
  const { state, retry } = useResource<Dataset[]>('/api/datasets')
  return <>
    <PageHeading title="Datasets">Browse synthetic fixture versions, critical cases, and evaluation coverage.</PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} />
      : !state.data.length ? <Feedback type="empty" message="No dataset versions are registered." /> : <div className="dataset-grid">
        {state.data.map(dataset => <Card className="dataset-card" key={dataset.version}>
          <div className="dataset-icon"><Database size={22} /></div><div className="dataset-title"><h2>{dataset.version}</h2><Badge className="neutral">Synthetic</Badge></div>
          <p><strong>{dataset.case_count}</strong> cases <span>·</span> <strong>{dataset.critical_count}</strong> critical</p>
          <div className="tags">{Object.keys(dataset.tags).slice(0, 4).map(tag => <Badge className="neutral" key={tag}>{human(tag)}</Badge>)}</div>
          <footer><span>{dataset.run_count ? `${dataset.run_count} recorded ${dataset.run_count === 1 ? 'run' : 'runs'}` : 'Evaluation pending'}</span>
            <Link className="table-link" to={datasetPath(dataset.version)}>View cases <ArrowRight size={15} /></Link></footer>
        </Card>)}
      </div>}
  </>
}

function DatasetScreen() {
  const { version = '' } = useParams()
  const { state, retry } = useResource<DatasetDetail>(`/api/datasets/${encodeURIComponent(version)}`)
  const [tag, setTag] = useState('')
  const dataset = state.status === 'ready' ? state.data : undefined
  const cases = dataset?.cases.filter(row => !tag || row.tags.includes(tag)) ?? []
  return <>
    <Link className="back-link" to="/datasets"><ArrowLeft size={16} /> Datasets</Link>
    <PageHeading title={version} action={<Badge className="neutral"><Database size={13} />Synthetic</Badge>}>
      {dataset ? `${dataset.case_count} cases · ${dataset.critical_count} critical · ${dataset.run_count ? `${dataset.run_count} recorded runs` : 'Evaluation pending'}` : 'Version details and synthetic cases.'}
    </PageHeading>
    {state.status === 'loading' ? <Feedback type="loading" /> : state.status === 'error' ? <Feedback type="error" message={state.message} retry={retry} /> : dataset && <>
      <Card className="list-card">
        <div className="section-head"><div><h2>Dataset cases</h2><p>{cases.length} of {dataset.case_count} cases</p></div>
          <label className="select-control"><ListFilter size={16} /><select aria-label="Filter by tag" value={tag} onChange={event => setTag(event.target.value)}>
            <option value="">All tags</option>{Object.entries(dataset.tags).map(([name, count]) => <option value={name} key={name}>{human(name)} ({count})</option>)}
          </select></label></div>
        {cases.length ? <div className="table-wrap" tabIndex={0} aria-label="Dataset cases"><table>
          <thead><tr><th>Case</th><th>Subject</th><th>Expected category</th><th>Tags</th></tr></thead>
          <tbody>{cases.map(row => <tr key={row.id}><td className="mono">{row.id}{row.critical && <small className="text-warning">Critical case</small>}</td>
            <td>{row.subject}</td><td>{human(row.category)}</td><td><div className="tags">{row.tags.map(value => <Badge className="neutral" key={value}>{human(value)}</Badge>)}</div></td></tr>)}</tbody>
        </table></div> : <div className="inline-empty">No cases match this tag.</div>}
      </Card>
      <p className="hash-line">Dataset SHA-256 <code>{dataset.sha256}</code></p>
    </>}
  </>
}

export function App() {
  const location = useLocation()
  const [theme, setTheme] = useState(() => localStorage.getItem('release-gate-theme') === 'dark' ? 'dark' : 'light')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('release-gate-theme', theme)
  }, [theme])
  const section = location.pathname.startsWith('/runs') ? 'Runs' : location.pathname.startsWith('/datasets') ? 'Datasets' : 'Overview'
  return <div className="shell">
    <a href="#main-content" className="skip-link">Skip to content</a>
    <aside className="sidebar">
      <Link to="/" className="brand"><span className="brand-icon"><Layers3 size={22} /></span><span><strong>Release Gate</strong><small>TriageFlow</small></span></Link>
      <nav aria-label="Main navigation" className="nav">
        <NavLink to="/" end><LayoutDashboard size={17} />Overview</NavLink>
        <NavLink to="/runs"><GitPullRequest size={17} />Runs</NavLink>
        <NavLink to="/datasets"><Database size={17} />Datasets</NavLink>
      </nav>
      <div className="side-footer"><FlaskConical size={17} /><div><strong>Fake target</strong><span>Local demo workspace</span></div></div>
    </aside>
    <div className="workspace">
      <div className="topbar">
        <div className="breadcrumb"><span>TriageFlow</span><ChevronRight size={14} /><strong>{section}</strong></div>
        <div className="top-controls"><Badge className="demo-badge"><FlaskConical size={14} />Demo data</Badge>
          <Button className="theme-toggle" variant="ghost" aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
            {theme === 'light' ? <Moon size={17} /> : <Sun size={17} />}
          </Button>
        </div>
      </div>
      <main id="main-content" className="main-content">
        <Routes>
          <Route path="/" element={<Overview />} /><Route path="/runs" element={<Runs />} />
          <Route path="/runs/:runId" element={<RunDetailScreen key={location.pathname} />} />
          <Route path="/runs/:runId/cases/:caseId" element={<Comparison />} />
          <Route path="/datasets" element={<Datasets />} /><Route path="/datasets/:version" element={<DatasetScreen key={location.pathname} />} />
          <Route path="*" element={<Feedback type="empty" message="This page could not be found." />} />
        </Routes>
      </main>
    </div>
  </div>
}
