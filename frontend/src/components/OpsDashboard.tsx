import React, { useState } from 'react'
import { ConversationSummary, OpsMetrics } from '../types'
import { StatusBadge } from './StatusBadge'
import {
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Eye,
  EyeOff,
  IndianRupee,
  RefreshCw,
  Search,
  ShieldCheck,
  TrendingUp,
  Users,
  X,
} from 'lucide-react'

interface Props {
  metrics: OpsMetrics | null
  items: ConversationSummary[]
  selectedId: string | null
  onSelect: (id: string) => void
  filters: {
    status: string
    reason_code: string
    language: string
    brand: string
    search: string
  }
  onFilterChange: (next: Props['filters']) => void
  tmsKey: string
  onTmsKeyChange: (k: string) => void
  onProvisionAndSync: () => void
  onSyncOnly: () => void
  syncing: boolean
}

export const OpsDashboard: React.FC<Props> = ({
  metrics,
  items,
  selectedId,
  onSelect,
  filters,
  onFilterChange,
  tmsKey,
  onTmsKeyChange,
  onProvisionAndSync,
  onSyncOnly,
  syncing,
}) => {
  const [showKey, setShowKey] = useState(false)
  const [copied, setCopied] = useState(false)

  const brands = [
    'Wakefit',
    'Plum',
    'boAt',
    'Bewakoof',
    'Snitch',
    'Sugar Cosmetics',
    'Lenskart Lite',
    'Mamaearth',
    'Bombay Shaving Co',
    'The Souled Store',
  ]
  const reasons = [
    'CUSTOMER_NOT_REACHABLE',
    'ADDRESS_ISSUE',
    'FUTURE_DELIVERY_REQUESTED',
    'CUSTOMER_REFUSED',
    'COD_NOT_READY',
  ]
  const states = [
    'AWAITING_REPLY',
    'AWAITING_CONFIRMATION',
    'REMINDED',
    'RESOLVED_REATTEMPT',
    'RESOLVED_ADDRESS',
    'RESOLVED_PREPAID',
    'RESOLVED_RTO',
    'HUMAN_TAKEOVER',
    'OPTED_OUT',
    'CLOSED_POLITELY',
  ]

  const hasActiveFilters = Boolean(
    filters.status || filters.reason_code || filters.language || filters.brand || filters.search,
  )

  const copyKey = async () => {
    if (!tmsKey) return
    await navigator.clipboard.writeText(tmsKey)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="space-y-5">
      {/* Sandbox Connection Bar */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs flex flex-wrap items-center gap-3 justify-between">
        <div className="flex items-center gap-2 flex-1 min-w-[280px]">
          <ShieldCheck className="w-5 h-5 text-emerald-600 shrink-0" />
          <div className="relative flex-1 flex items-center">
            <input
              type={showKey ? 'text' : 'password'}
              value={tmsKey}
              onChange={(e) => onTmsKeyChange(e.target.value)}
              placeholder="Paste TMS Sandbox API Key (or click Provision Demo Tenant)"
              aria-label="TMS Sandbox API Key"
              className="w-full rounded-lg border border-slate-300 pl-3 pr-20 py-1.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            <div className="absolute right-1.5 flex items-center gap-1">
              <button
                type="button"
                onClick={() => setShowKey((s) => !s)}
                aria-label={showKey ? 'Hide API key' : 'Show API key'}
                title={showKey ? 'Hide API key' : 'Show API key'}
                className="p-1 text-slate-400 hover:text-slate-700 rounded cursor-pointer"
              >
                {showKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={copyKey}
                disabled={!tmsKey}
                aria-label="Copy API key"
                title="Copy API key"
                className="p-1 text-slate-400 hover:text-slate-700 disabled:opacity-30 rounded cursor-pointer"
              >
                {copied ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}
              </button>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onSyncOnly}
            disabled={syncing || !tmsKey}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
            Poll TMS NDRs
          </button>
          <button
            type="button"
            onClick={onProvisionAndSync}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
          >
            {syncing ? 'Syncing...' : 'Provision Demo Tenant & Sync'}
          </button>
        </div>
      </div>

      {/* KPI Metrics Grid */}
      {metrics && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <MetricCard
            icon={<Users className="w-4 h-4 text-slate-500" />}
            label="Contacted"
            value={String(metrics.contacted)}
            sub={`${metrics.total_shipments} ingested`}
          />
          <MetricCard
            icon={<CheckCircle2 className="w-4 h-4 text-emerald-600" />}
            label="Resolved"
            value={String(metrics.resolved)}
            sub={`${metrics.human_takeover} takeover`}
          />
          <MetricCard
            icon={<TrendingUp className="w-4 h-4 text-emerald-600" />}
            label="Rescued %"
            value={`${metrics.rescued_pct}%`}
            sub={`${metrics.rescued} saved from RTO`}
            highlight
          />
          <MetricCard
            icon={<Clock className="w-4 h-4 text-blue-600" />}
            label="Median TTR"
            value={`${metrics.median_ttr_minutes}m`}
            sub="Target < 120m"
          />
          <MetricCard
            icon={<IndianRupee className="w-4 h-4 text-emerald-600" />}
            label="Cost / Rescue"
            value={`₹${metrics.cost_per_rescued_inr.toFixed(2)}`}
            sub="Finance cap < ₹10"
          />
          <MetricCard
            icon={<IndianRupee className="w-4 h-4 text-amber-600" />}
            label="Est. RTO Saved"
            value={`₹${metrics.estimated_savings_inr.toLocaleString('en-IN')}`}
            sub="@ ₹175/shipment"
          />
        </div>
      )}

      {/* Filters */}
      <div
        className={`rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs grid grid-cols-1 md:grid-cols-2 gap-2.5 items-center ${
          hasActiveFilters
            ? 'lg:grid-cols-[1.5fr_repeat(4,minmax(0,1fr))_auto]'
            : 'lg:grid-cols-[1.5fr_repeat(4,minmax(0,1fr))]'
        }`}
      >
        <div className="relative min-w-0">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="search"
            value={filters.search}
            onChange={(e) => onFilterChange({ ...filters, search: e.target.value })}
            placeholder="Search AWB, name, brand..."
            aria-label="Search shipments"
            className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />
        </div>
        <select
          aria-label="Filter by state"
          value={filters.status}
          onChange={(e) => onFilterChange({ ...filters, status: e.target.value })}
          className="w-full min-w-0 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm bg-white"
        >
          <option value="">All States</option>
          {states.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <select
          aria-label="Filter by reason"
          value={filters.reason_code}
          onChange={(e) => onFilterChange({ ...filters, reason_code: e.target.value })}
          className="w-full min-w-0 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm bg-white"
        >
          <option value="">All Failure Reasons</option>
          {reasons.map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
        <select
          aria-label="Filter by language"
          value={filters.language}
          onChange={(e) => onFilterChange({ ...filters, language: e.target.value })}
          className="w-full min-w-0 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm bg-white"
        >
          <option value="">All Languages</option>
          <option value="en">English (en)</option>
          <option value="hinglish">Hinglish</option>
          <option value="hi">Hindi (हिन्दी)</option>
          <option value="ta">Tamil (தமிழ்)</option>
        </select>
        <select
          aria-label="Filter by brand"
          value={filters.brand}
          onChange={(e) => onFilterChange({ ...filters, brand: e.target.value })}
          className="w-full min-w-0 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm bg-white"
        >
          <option value="">All Pilot Brands</option>
          {brands.map((b) => (
            <option key={b} value={b}>{b}</option>
          ))}
        </select>
        {hasActiveFilters && (
          <button
            type="button"
            onClick={() => onFilterChange({ status: '', reason_code: '', language: '', brand: '', search: '' })}
            className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-slate-100 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-200 whitespace-nowrap cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
            Clear
          </button>
        )}
      </div>

      {/* Live NDR Table */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden">
        <div tabIndex={0} role="region" aria-labelledby="ndr-table-caption" className="table-wrapper">
          <table className="ndr-table text-left text-sm">
            <caption id="ndr-table-caption" className="sr-only">
              Live NDR Rescue Conversations Queue
            </caption>
            <thead className="bg-slate-100 text-xs uppercase text-slate-600 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 font-semibold">AWB</th>
                <th className="px-4 py-3 font-semibold">Brand</th>
                <th className="px-4 py-3 font-semibold">Reason</th>
                <th className="px-4 py-3 font-semibold">Lang</th>
                <th className="px-4 py-3 font-semibold">COD</th>
                <th className="px-4 py-3 font-semibold">Conversation State</th>
                <th className="px-4 py-3 font-semibold">TMS Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                    No NDR conversations match your filters. Click <strong>Provision Demo Tenant &amp; Sync</strong> or spawn one in WhatsApp Simulator.
                  </td>
                </tr>
              )}
              {items.map((row) => {
                const active = row.conversation_id === selectedId
                return (
                  <tr
                    key={row.conversation_id}
                    onClick={() => onSelect(row.conversation_id)}
                    className={`cursor-pointer transition-colors ${
                      active ? 'bg-emerald-50 ring-1 ring-inset ring-emerald-300' : 'hover:bg-slate-50'
                    }`}
                  >
                    <th scope="row" className="px-4 py-3 font-mono text-xs font-semibold text-slate-900 bg-inherit whitespace-nowrap">
                      {row.awb}
                    </th>
                    <td data-label="Brand" className="px-4 py-3 text-slate-800 whitespace-nowrap">{row.brand}</td>
                    <td data-label="Reason" className="px-4 py-3 text-xs text-slate-600">{row.reason_code}</td>
                    <td data-label="Lang" className="px-4 py-3 uppercase text-xs font-semibold text-slate-600">{row.language}</td>
                    <td data-label="COD" className="px-4 py-3 whitespace-nowrap">₹{row.cod_amount}</td>
                    <td data-label="State" className="px-4 py-3">
                      <StatusBadge state={row.conversation_state} />
                    </td>
                    <td data-label="TMS Status" className="px-4 py-3 text-xs font-mono text-slate-700">{row.shipment_status}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

const MetricCard: React.FC<{ icon: React.ReactNode; label: string; value: string; sub: string; highlight?: boolean }> = ({
  icon,
  label,
  value,
  sub,
  highlight,
}) => (
  <div className={`rounded-xl border p-3.5 shadow-xs ${highlight ? 'border-emerald-200 bg-emerald-50/60' : 'border-slate-200 bg-white'}`}>
    <div className="flex items-center justify-between text-xs font-medium text-slate-500">
      <span>{label}</span>
      {icon}
    </div>
    <div className="mt-1 text-xl font-bold text-slate-900">{value}</div>
    <div className="mt-0.5 text-xs text-slate-500">{sub}</div>
  </div>
)
