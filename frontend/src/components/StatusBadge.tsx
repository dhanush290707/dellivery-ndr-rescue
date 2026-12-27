import React from 'react'

const STATE_STYLES: Record<string, string> = {
  AWAITING_REPLY: 'bg-amber-100 text-amber-800 border-amber-200',
  REMINDED: 'bg-amber-100 text-amber-800 border-amber-200',
  AWAITING_CONFIRMATION: 'bg-blue-100 text-blue-800 border-blue-200',
  RESOLVED_REATTEMPT: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  RESOLVED_ADDRESS: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  RESOLVED_PREPAID: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  RESOLVED_RTO: 'bg-slate-200 text-slate-700 border-slate-300',
  CLOSED_POLITELY: 'bg-slate-200 text-slate-700 border-slate-300',
  HUMAN_TAKEOVER: 'bg-indigo-100 text-indigo-800 border-indigo-200',
  OPTED_OUT: 'bg-rose-100 text-rose-800 border-rose-200',
}

export const StatusBadge: React.FC<{ state: string; className?: string }> = ({ state, className = '' }) => (
  <span
    className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-tight whitespace-nowrap ${
      STATE_STYLES[state] || 'bg-slate-100 text-slate-700 border-slate-200'
    } ${className}`}
  >
    {state}
  </span>
)
