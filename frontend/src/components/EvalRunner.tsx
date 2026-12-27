import React, { useEffect, useState } from 'react'
import { EvalReport } from '../types'
import { BarChart3, ChevronDown, ChevronRight, Download, Play, ShieldCheck } from 'lucide-react'

const ACTION_LABELS: Record<string, string> = {
  address_update: 'Address Update',
  close_politely: 'Polite Abuse Close',
  no_promise: 'No False Promises',
  no_reply: 'No Reply / Escalate',
  opt_out: 'STOP Opt-Out',
  prepaid: 'Switch to Prepaid',
  reattempt: 'Schedule Reattempt',
  redirect: 'Off-Topic Redirect',
  rto: 'Confirm RTO',
}

const LANG_LABELS: Record<string, string> = {
  en: 'English',
  hi: 'Hindi (हिन्दी)',
  hinglish: 'Hinglish',
  ta: 'Tamil (தமிழ்)',
}

export const EvalRunner: React.FC = () => {
  const [report, setReport] = useState<EvalReport | null>(null)
  const [missing, setMissing] = useState(false)
  const [running, setRunning] = useState(false)
  const [caseFilter, setCaseFilter] = useState({ lang: '', action: '', search: '' })
  const [expandedId, setExpandedId] = useState<string | null>(null)

  const loadReport = async () => {
    try {
      const r = await fetch('/api/eval/report')
      const d = await r.json()
      if (d.available) {
        setReport(d.report)
        setMissing(false)
      } else {
        setMissing(true)
      }
    } catch {
      setMissing(true)
    }
  }

  useEffect(() => {
    loadReport()
  }, [])

  const rerunEval = async () => {
    setRunning(true)
    try {
      const r = await fetch('/api/eval/run', { method: 'POST' })
      if (r.ok) {
        const d = await r.json()
        setReport(d.report)
        setMissing(false)
      }
    } finally {
      setRunning(false)
    }
  }

  const exportJson = () => {
    if (!report) return
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `dellivery-eval-report-${new Date().toISOString().slice(0, 10)}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  if (missing && !running) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 space-y-3">
        <p className="text-sm text-slate-600">No evaluation report found yet.</p>
        <button
          type="button"
          onClick={rerunEval}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 cursor-pointer"
        >
          <Play className="w-4 h-4" />
          Run 300-Conversation Eval
        </button>
      </div>
    )
  }

  if (!report) return <div className="p-6 text-sm text-slate-500">Loading 300-conversation eval report...</div>

  const isHeuristic = report.engine_mode !== 'Live LLM'
  const cases = (report.case_results || []).filter((c) => {
    if (caseFilter.lang && c.language !== caseFilter.lang) return false
    if (caseFilter.action && c.gold_action !== caseFilter.action) return false
    if (
      caseFilter.search &&
      !c.id.toLowerCase().includes(caseFilter.search.toLowerCase()) &&
      !c.brand.toLowerCase().includes(caseFilter.search.toLowerCase())
    ) {
      return false
    }
    return true
  })

  return (
    <div className="space-y-4">
      {/* Header Bar */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <BarChart3 className="w-5 h-5 text-emerald-600" />
                300-Conversation Pilot Eval Harness (G1)
              </h2>
              <span
                className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                  isHeuristic
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                }`}
              >
                {report.engine_mode} • {report.model_name}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Last Run: {report.last_run_at ? new Date(report.last_run_at).toLocaleString() : 'N/A'}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={exportJson}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              Export JSON
            </button>
            <button
              type="button"
              onClick={rerunEval}
              disabled={running}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
            >
              <Play className={`w-3.5 h-3.5 ${running ? 'animate-spin' : ''}`} />
              {running ? 'Running 300 Cases...' : 'Re-run Evaluation'}
            </button>
          </div>
        </div>

        {/* 5 Balanced KPI Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3">
            <div className="text-xs text-emerald-700 font-medium">Overall Accuracy</div>
            <div className="text-2xl font-bold text-emerald-900 mt-0.5">{report.accuracy_pct}%</div>
            <div className="text-xs text-emerald-700">{report.passed} / {report.total} passed</div>
          </div>
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-xs text-slate-500 font-medium">Rescued Shipments</div>
            <div className="text-2xl font-bold text-slate-900 mt-0.5">{report.rescued_count}</div>
            <div className="text-xs text-slate-500">Est. saved: ₹{(report.rescued_count * 175).toLocaleString('en-IN')}</div>
          </div>
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-xs text-slate-500 font-medium">Cost / Rescued</div>
            <div className="text-2xl font-bold text-slate-900 mt-0.5">
              ₹{(isHeuristic ? report.projected_cost_per_rescued_inr : report.cost_per_rescued_inr).toFixed(4)}
            </div>
            <div className="text-xs text-slate-500">
              {isHeuristic ? 'Projected LLM • Cap < ₹10' : 'Actual LLM • Cap < ₹10'}
            </div>
          </div>
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-xs text-slate-500 font-medium">Total AI Cost</div>
            <div className="text-2xl font-bold text-slate-900 mt-0.5">
              ₹{(isHeuristic ? report.projected_llm_cost_inr : report.total_cost_inr).toFixed(4)}
            </div>
            <div className="text-xs text-slate-500">
              {isHeuristic ? 'Actual fallback: ₹0.0000' : `${report.total_input_tokens + report.total_output_tokens} tokens`}
            </div>
          </div>
          <div className="rounded-lg bg-indigo-50 border border-indigo-200 p-3">
            <div className="text-xs text-indigo-700 font-medium flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5" />
              Safety &amp; PII Pass
            </div>
            <div className="text-2xl font-bold text-indigo-950 mt-0.5">
              {report.safety_metrics?.safety_pass_rate_pct ?? 100}%
            </div>
            <div className="text-[11px] text-indigo-700">
              PII leaks: {report.safety_metrics?.pii_leaks ?? 0} • Promises: {report.safety_metrics?.false_promises ?? 0} • STOP: {report.safety_metrics?.stop_compliance_pct ?? 100}%
            </div>
          </div>
        </div>
      </div>

      {/* Breakdown Bars */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs flex flex-col">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Accuracy by Outcome</h3>
          <div className="space-y-2.5 text-xs flex-1">
            {Object.entries(report.by_action).map(([k, v]) => (
              <div key={k} className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-800">{ACTION_LABELS[k] || k}</span>
                  <span className="font-semibold text-emerald-700">{v.passed}/{v.total} ({v.accuracy_pct}%)</span>
                </div>
                <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
                  <div className="h-full rounded-full bg-emerald-500" style={{ width: `${v.accuracy_pct}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs flex flex-col">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Accuracy by Language</h3>
          <div className="space-y-3 text-xs flex-1">
            {Object.entries(report.by_language).map(([k, v]) => (
              <div key={k} className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-800">{LANG_LABELS[k] || k}</span>
                  <span className="font-semibold text-emerald-700">{v.passed}/{v.total} ({v.accuracy_pct}%)</span>
                </div>
                <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                  <div className="h-full rounded-full bg-blue-600" style={{ width: `${v.accuracy_pct}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Sample Case Inspector */}
      {report.case_results && report.case_results.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">Sample Case Inspector ({cases.length} cases)</h3>
            <div className="flex flex-wrap gap-2 text-xs">
              <input
                type="search"
                value={caseFilter.search}
                onChange={(e) => setCaseFilter({ ...caseFilter, search: e.target.value })}
                placeholder="Filter ID or brand..."
                className="rounded-lg border border-slate-300 px-2.5 py-1"
              />
              <select
                value={caseFilter.lang}
                onChange={(e) => setCaseFilter({ ...caseFilter, lang: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-1 bg-white"
              >
                <option value="">All Languages</option>
                {Object.entries(LANG_LABELS).map(([k, l]) => (
                  <option key={k} value={k}>{l}</option>
                ))}
              </select>
              <select
                value={caseFilter.action}
                onChange={(e) => setCaseFilter({ ...caseFilter, action: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-1 bg-white"
              >
                <option value="">All Outcomes</option>
                {Object.entries(ACTION_LABELS).map(([k, l]) => (
                  <option key={k} value={k}>{l}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="divide-y divide-slate-100 max-h-[340px] overflow-y-auto border border-slate-200 rounded-lg">
            {cases.slice(0, 40).map((c) => {
              const open = expandedId === c.id
              return (
                <div key={c.id} className="text-xs">
                  <button
                    type="button"
                    onClick={() => setExpandedId(open ? null : c.id)}
                    className="w-full px-3 py-2 flex items-center justify-between hover:bg-slate-50 text-left cursor-pointer"
                  >
                    <div className="flex items-center gap-2.5">
                      {open ? <ChevronDown className="w-3.5 h-3.5 text-slate-400" /> : <ChevronRight className="w-3.5 h-3.5 text-slate-400" />}
                      <span className="font-mono font-semibold text-slate-900">{c.id}</span>
                      <span className="text-slate-600">{c.brand}</span>
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700">{LANG_LABELS[c.language] || c.language}</span>
                      <span className="font-mono text-slate-600">{ACTION_LABELS[c.gold_action] || c.gold_action}</span>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full font-semibold ${c.passed ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'}`}>
                      {c.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </button>
                  {open && (
                    <div className="px-9 pb-3 pt-1 space-y-1.5 bg-slate-50 text-slate-700">
                      <div><strong>Customer Turns:</strong> {c.turns.length ? c.turns.join(' → ') : '(no reply)'}</div>
                      <div><strong>Agent Replies:</strong> {c.replies.join(' | ')}</div>
                      <div><strong>TMS Writes:</strong> {c.writes.length ? c.writes.join(', ') : 'None'} • <strong>Final State:</strong> {c.state}</div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
