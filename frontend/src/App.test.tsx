import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { App } from './App'

vi.mock('recharts', () => {
  const chart = () => null
  return { CartesianGrid: chart, Line: chart, LineChart: chart, ResponsiveContainer: chart, Tooltip: chart, XAxis: chart, YAxis: chart }
})

const run = {
  id: 2, recorded_at: '2026-12-24T10:00:00Z', dataset_version: 'heldout-v1', model: 'fake-triage-broken',
  prompt_version: 'fake-v1', scorer_version: 'rules-v1', demo: true, decision: 'FAIL', case_count: 2,
  expected_case_count: 2, regression_count: 1,
  metrics: { sales_lead_recall: { candidate: 0.5, baseline: 1, drop_pp: 50 }, cost_usd: { candidate: null, baseline: null } },
}
const caseData = {
  id: 'lead-2', critical: true, tags: ['prompt_injection'], status: 'scored',
  output: { category: 'other', fields: { need: '<script>plain text</script>' } },
  scores: { schema_valid: true, category_match: false, field_matches: { need: false } },
}
const detail = {
  ...run,
  report: {
    cases: [caseData, { ...caseData, id: 'support-1', critical: false, scores: { schema_valid: true, category_match: true, field_matches: {} } }],
    gate: { blocking_rules: ['Critical case failed: lead-2'], warnings: [], regressions: [{ id: 'lead-2', checks: ['category'] }] },
  },
  baseline_outputs: { 'lead-2': { category: 'sales_lead', fields: { need: 'quote' } } },
}

function renderPath(path: string, respond: (path: string) => unknown, status = 200) {
  const call = vi.fn(async (input: string) => ({ ok: status === 200, status, json: async () => respond(input) }))
  vi.stubGlobal('fetch', call)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return call
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('shows recorded demo runs, pending cost and both themes', async () => {
  renderPath('/', () => [run])
  expect(await screen.findByText('Latest gate decision')).toBeVisible()
  expect(screen.getByText('Demo data')).toBeVisible()
  expect(screen.getByText('50.0%')).toBeVisible()
  expect(screen.getAllByText('Pending').length).toBeGreaterThan(0)
  await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
  expect(document.documentElement.dataset.theme).toBe('dark')
})

it('filters case results and opens an escaped side-by-side comparison', async () => {
  renderPath('/runs/2', () => detail)
  expect(await screen.findByText('Critical case failed: lead-2')).toBeVisible()
  await userEvent.selectOptions(screen.getByLabelText('Filter case results'), 'regressed')
  expect(screen.queryByText('support-1')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', { name: 'Compare lead-2' }))
  expect(await screen.findByText('Baseline output')).toBeVisible()
  expect(screen.getByText('sales_lead')).toBeVisible()
  expect(screen.getByText('<script>plain text</script>')).toBeVisible()
  expect(document.querySelector('script')).toBeNull()
  expect(screen.getAllByText('Changed')).toHaveLength(2)
})

it('lists pending datasets and lets users filter critical cases by tag', async () => {
  const dataset = {
    version: 'heldout-v2', sha256: 'synthetic-hash', case_count: 40, critical_count: 4,
    tags: { prompt_injection: 4, vague: 3 }, run_count: 0,
    cases: [{ id: 'held-10', subject: 'Sample', category: 'support', critical: true, tags: ['prompt_injection'] }],
  }
  renderPath('/datasets', (path) => path === '/api/datasets' ? [dataset] : dataset)
  expect(await screen.findByText('Evaluation pending')).toBeVisible()
  await userEvent.click(screen.getByRole('link', { name: 'View cases' }))
  const table = await screen.findByRole('table')
  expect(within(table).getByText('Critical case')).toBeVisible()
  await userEvent.selectOptions(screen.getByLabelText('Filter by tag'), 'vague')
  expect(screen.getByText('No cases match this tag.')).toBeVisible()
})

it('shows an empty state when no runs are recorded', async () => {
  renderPath('/', () => [])
  expect(await screen.findByText('Demo runs will appear here once recorded.')).toBeVisible()
})

it('shows a retriable error for a failed history request', async () => {
  const fetch = renderPath('/runs/3', () => null, 503)
  expect(await screen.findByRole('alert')).toHaveTextContent('The history API is unavailable.')
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByRole('alert')
  expect(fetch).toHaveBeenCalledTimes(2)
})
