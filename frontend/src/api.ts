import { useEffect, useState } from 'react'

export type Decision = 'PASS' | 'FAIL' | 'INCOMPLETE' | 'UNGATED'
export type MetricKey = 'sales_lead_recall' | 'field_accuracy' | 'p95_latency_ms' | 'cost_usd'
export type Metric = { baseline: number | null; candidate: number | null; drop_pp?: number }
export type Run = {
  id: number
  recorded_at: string
  dataset_version: string
  model: string
  prompt_version: string | null
  scorer_version: string
  decision: Decision
  case_count: number
  expected_case_count: number
  regression_count: number
  metrics: Partial<Record<MetricKey, Metric>>
  demo: true
}
export type RunCase = {
  id: string
  critical: boolean
  tags: string[]
  status: string
  error_code?: string
  expected: unknown
  output: unknown
  scores: { schema_valid: boolean; category_match: boolean; field_matches: Record<string, boolean> } | null
}
export type RunDetail = Run & {
  report: { cases: RunCase[]; gate?: { blocking_rules?: string[]; warnings?: string[]; regressions?: { id: string; checks: string[] }[] } }
  baseline_outputs: Record<string, unknown>
}
export type Dataset = {
  version: string
  sha256: string
  case_count: number
  critical_count: number
  tags: Record<string, number>
  run_count: number
}
export type DatasetDetail = Dataset & {
  cases: { id: string; subject: string; category: string; tags: string[]; critical: boolean }[]
}

type State<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }

export function useResource<T>(path: string) {
  const [query, setQuery] = useState({ path, attempt: 0 })
  const [result, setResult] = useState<{ key: string; state: State<T> }>()
  const attempt = query.path === path ? query.attempt : 0
  const key = `${path}:${attempt}`
  useEffect(() => {
    const controller = new AbortController()
    async function get() {
      try {
        const response = await fetch(path, { signal: controller.signal })
        if (!response.ok) {
          throw new Error(response.status === 404 ? 'This record could not be found.' : 'The history API is unavailable.')
        }
        const data: T = await response.json()
        if (!controller.signal.aborted) setResult({ key, state: { status: 'ready', data } })
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult({ key, state: { status: 'error', message: error instanceof Error ? error.message : 'Could not load data.' } })
        }
      }
    }
    void get()
    return () => controller.abort()
  }, [key, path])
  const state: State<T> = result?.key === key ? result.state : { status: 'loading' }
  return { state, retry: () => setQuery({ path, attempt: attempt + 1 }) }
}
