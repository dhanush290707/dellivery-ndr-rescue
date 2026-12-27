import React, { useEffect, useRef, useState } from 'react'
import { ConversationDetail } from '../types'
import { StatusBadge } from './StatusBadge'
import {
  Bell,
  Bot,
  CalendarClock,
  CheckCheck,
  Clock,
  Eye,
  EyeOff,
  MapPin,
  PhoneCall,
  Send,
  ShieldAlert,
  ShieldBan,
  UserCheck,
  X,
} from 'lucide-react'

interface Props {
  detail: ConversationDetail | null
  onClose: () => void
  onRefresh: () => void
}

export const ShipmentDetail: React.FC<Props> = ({ detail, onClose, onRefresh }) => {
  const [showMasked, setShowMasked] = useState(false)
  const [opsText, setOpsText] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionErr, setActionErr] = useState<string | null>(null)

  // Voice dialog state
  const [voiceScript, setVoiceScript] = useState<{
    script: string
    tts_lang: string
    options: Array<{ digit: string; label: string }>
  } | null>(null)
  const voiceDialogRef = useRef<HTMLDialogElement>(null)

  // Manual Reattempt modal state
  const reattemptDialogRef = useRef<HTMLDialogElement>(null)
  const todayStr = new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10)
  const maxDateStr = new Date(Date.now() + (3 * 86400 + 5.5 * 3600) * 1000).toISOString().slice(0, 10)
  const [reattemptDate, setReattemptDate] = useState(todayStr)
  const [reattemptSlot, setReattemptSlot] = useState<'morning' | 'afternoon' | 'evening'>('morning')

  // Manual Address modal state
  const addressDialogRef = useRef<HTMLDialogElement>(null)
  const [addrForm, setAddrForm] = useState({ line1: '', landmark: '', city: '', pincode: '' })
  const [pinStatus, setPinStatus] = useState<{ checked: boolean; ok: boolean; msg: string } | null>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && detail) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [detail, onClose])

  useEffect(() => {
    setActionErr(null)
    if (detail) {
      setAddrForm({
        line1: detail.shipment.address.line1 || '',
        landmark: detail.shipment.address.landmark || '',
        city: detail.shipment.address.city || '',
        pincode: detail.shipment.address.pincode || '',
      })
      setPinStatus(null)
    }
  }, [detail?.conversation.id])

  if (!detail) return null

  const { conversation: conv, shipment: ship, messages, timeline, writeback_jobs } = detail
  const isOptedOut = ship.opted_out || conv.state === 'OPTED_OUT'
  const optOutTooltip = 'Disabled: Customer opted out via STOP'

  const toggleTakeover = async () => {
    if (isOptedOut) return
    setBusy(true)
    setActionErr(null)
    try {
      const res = await fetch(`/api/ops/conversations/${conv.id}/takeover`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ takeover: !conv.human_takeover }),
      })
      if (!res.ok) setActionErr((await res.json()).detail || 'Action failed')
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  const sendOpsReply = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!opsText.trim() || isOptedOut) return
    setBusy(true)
    setActionErr(null)
    try {
      const res = await fetch(`/api/ops/conversations/${conv.id}/reply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: opsText.trim() }),
      })
      if (!res.ok) setActionErr((await res.json()).detail || 'Reply failed')
      else setOpsText('')
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  const sendReminder = async () => {
    if (isOptedOut) return
    setBusy(true)
    setActionErr(null)
    try {
      const res = await fetch(`/api/chat/conversations/${conv.id}/remind`, { method: 'POST' })
      if (!res.ok) setActionErr((await res.json()).detail || 'Reminder failed')
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  const triggerManualAction = async (action_type: string, payload: Record<string, unknown>) => {
    setBusy(true)
    setActionErr(null)
    try {
      const res = await fetch(`/api/ops/conversations/${conv.id}/manual-action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action_type, payload }),
      })
      if (!res.ok) {
        const d = await res.json()
        setActionErr(d.detail || 'Manual TMS action failed')
        return false
      }
      onRefresh()
      return true
    } finally {
      setBusy(false)
    }
  }

  const openVoiceFallback = async () => {
    if (isOptedOut) return
    const res = await fetch(`/api/chat/conversations/${conv.id}/voice-script`)
    if (!res.ok) {
      setActionErr((await res.json()).detail || 'Voice script unavailable')
      return
    }
    const data = await res.json()
    setVoiceScript(data)
    voiceDialogRef.current?.showModal()
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
      const utter = new SpeechSynthesisUtterance(data.script)
      utter.lang = data.tts_lang || 'en-IN'
      window.speechSynthesis.speak(utter)
    }
  }

  const submitVoiceDigit = async (digit: string) => {
    setBusy(true)
    try {
      await fetch(`/api/chat/conversations/${conv.id}/voice-dtmf`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ digit }),
      })
      if ('speechSynthesis' in window) window.speechSynthesis.cancel()
      voiceDialogRef.current?.close()
      onRefresh()
    } finally {
      setBusy(false)
    }
  }

  const verifyPincodeInModal = async () => {
    const res = await fetch(`/api/ops/pincodes/${encodeURIComponent(addrForm.pincode)}?conversation_id=${conv.id}`)
    const data = await res.json()
    setPinStatus({
      checked: true,
      ok: Boolean(data.valid && data.serviceable),
      msg: data.valid && data.serviceable ? 'Serviceable pincode verified' : `Rejected (${data.reason || 'unserviceable'})`,
    })
  }

  const displayName = showMasked ? ship.masked_customer_name : ship.customer_name
  const displayPhone = showMasked ? ship.masked_phone : ship.phone
  const displayAddr = showMasked ? ship.masked_address : ship.address

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      {/* Backdrop */}
      <div
        onClick={onClose}
        aria-hidden="true"
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
      />

      {/* Slide-Over Drawer */}
      <aside
        aria-label="Shipment Inspection Drawer"
        className="relative z-50 w-full max-w-4xl bg-slate-50 h-full shadow-2xl border-l border-slate-200 flex flex-col overflow-hidden"
      >
        {/* Drawer Header */}
        <div className="bg-white border-b border-slate-200 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono font-bold text-base text-slate-900">{ship.awb}</span>
              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-slate-700 font-medium">
                {ship.brand}
              </span>
              <StatusBadge state={conv.state} />
              <span className="text-xs font-mono text-slate-500">TMS: {ship.status}</span>
            </div>
            <p className="text-xs text-slate-600 mt-1">
              <strong>{displayName}</strong> • Phone: <span className="font-mono">{displayPhone}</span> • ₹{ship.cod_amount} ({ship.payment_mode})
              <br />
              <span className="text-slate-500">
                Address: {displayAddr.line1}
                {displayAddr.landmark ? `, ${displayAddr.landmark}` : ''}, {displayAddr.city} — {displayAddr.pincode}
              </span>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            className="rounded-lg border border-slate-300 p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Non-Wrapping Action Toolbar */}
        <div className="bg-slate-100 border-b border-slate-200 px-5 py-2.5 flex items-center gap-2 overflow-x-auto shrink-0">
          <button
            type="button"
            onClick={() => setShowMasked((s) => !s)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold whitespace-nowrap cursor-pointer ${
              showMasked
                ? 'bg-slate-900 text-white border-slate-900'
                : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
            }`}
          >
            {showMasked ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
            {showMasked ? 'Showing PII-Masked View' : 'PII-Masked LLM/Log View'}
          </button>

          <button
            type="button"
            onClick={sendReminder}
            disabled={busy || isOptedOut}
            title={isOptedOut ? optOutTooltip : 'Send single reminder'}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-45 disabled:cursor-not-allowed whitespace-nowrap cursor-pointer"
          >
            <Bell className="w-3.5 h-3.5" />
            {conv.reminder_sent ? 'Escalate (1 Sent)' : 'Send Reminder'}
          </button>

          <button
            type="button"
            onClick={openVoiceFallback}
            disabled={busy || isOptedOut}
            title={isOptedOut ? optOutTooltip : 'Initiate Outbound Voice Call'}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-900 hover:bg-indigo-100 disabled:opacity-45 disabled:cursor-not-allowed whitespace-nowrap cursor-pointer"
          >
            <PhoneCall className="w-3.5 h-3.5" />
            Voice Call (Bonus)
          </button>

          <button
            type="button"
            onClick={toggleTakeover}
            disabled={busy || isOptedOut}
            title={isOptedOut ? optOutTooltip : 'Toggle human ops takeover'}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer ${
              conv.human_takeover ? 'bg-indigo-600 text-white hover:bg-indigo-700' : 'bg-slate-900 text-white hover:bg-slate-800'
            }`}
          >
            {conv.human_takeover ? <Bot className="w-3.5 h-3.5" /> : <UserCheck className="w-3.5 h-3.5" />}
            {conv.human_takeover ? 'Resume AI' : 'Human Takeover'}
          </button>
        </div>

        {/* Opt-Out Compliance Banner */}
        {isOptedOut && (
          <div className="bg-rose-50 border-b border-rose-200 px-5 py-2 flex items-center gap-2 text-xs text-rose-800 font-medium shrink-0">
            <ShieldBan className="w-4 h-4 text-rose-600 shrink-0" />
            Disabled: Customer opted out via STOP. Outreach, Human Takeover, Voice Call, and Prepaid/Reschedule actions are locked. Only Audit inspection and RTO closure remain enabled.
          </div>
        )}

        {actionErr && (
          <div className="bg-rose-50 border-b border-rose-200 px-5 py-2 text-xs text-rose-700 shrink-0">
            {actionErr}
          </div>
        )}

        {/* Drawer Body */}
        <div className="flex-1 overflow-y-auto p-5 grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Transcript & Manual Overrides */}
          <div className="lg:col-span-7 flex flex-col rounded-xl border border-slate-200 bg-white overflow-hidden shadow-xs">
            <div className="flex-1 p-4 space-y-3 max-h-[420px] overflow-y-auto bg-[#efeae2]">
              {messages.map((m) => {
                const isCust = m.sender === 'customer'
                const display = showMasked ? m.masked_text || m.text : m.text
                return (
                  <div key={m.id} className={`flex ${isCust ? 'justify-start' : 'justify-end'}`}>
                    <div
                      className={`max-w-[84%] rounded-xl px-3.5 py-2 text-sm shadow-xs ${
                        isCust
                          ? 'bg-white text-slate-900 rounded-tl-none'
                          : m.sender === 'ops'
                          ? 'bg-indigo-100 text-indigo-950 rounded-tr-none border border-indigo-200'
                          : m.sender === 'voice'
                          ? 'bg-violet-100 text-violet-950 rounded-tr-none border border-violet-200'
                          : 'bg-[#d9fdd3] text-slate-900 rounded-tr-none'
                      }`}
                    >
                      <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 mb-0.5">
                        {m.sender === 'customer'
                          ? 'Customer'
                          : m.sender === 'ops'
                          ? 'Human Ops Agent'
                          : m.sender === 'voice'
                          ? 'Outbound Voice AI'
                          : 'AI WhatsApp Agent'}
                      </div>
                      <div className="whitespace-pre-wrap">{display}</div>
                      <div className="flex items-center justify-end gap-1 mt-1 text-[10px] text-slate-500">
                        <span>{m.language}</span>
                        {!isCust && <CheckCheck className="w-3 h-3 text-sky-600" />}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>

            <div className="p-3 border-t border-slate-200 bg-white space-y-2.5">
              <form onSubmit={sendOpsReply} className="flex gap-2">
                <input
                  type="text"
                  value={opsText}
                  onChange={(e) => setOpsText(e.target.value)}
                  disabled={isOptedOut}
                  title={isOptedOut ? optOutTooltip : undefined}
                  placeholder={isOptedOut ? optOutTooltip : 'Type human ops reply (activates Human Takeover)...'}
                  className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-slate-100"
                />
                <button
                  type="submit"
                  disabled={busy || isOptedOut || !opsText.trim()}
                  title={isOptedOut ? optOutTooltip : 'Send ops reply'}
                  className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" />
                  Send
                </button>
              </form>

              <div className="flex flex-wrap items-center gap-2 text-xs pt-1 border-t border-slate-100">
                <span className="text-slate-500 font-semibold">Manual TMS Overrides:</span>
                <button
                  type="button"
                  onClick={() => reattemptDialogRef.current?.showModal()}
                  disabled={busy || isOptedOut}
                  title={isOptedOut ? optOutTooltip : 'Manually schedule reattempt'}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-50 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
                >
                  <CalendarClock className="w-3.5 h-3.5 text-emerald-600" />
                  Reschedule Reattempt
                </button>
                <button
                  type="button"
                  onClick={() => addressDialogRef.current?.showModal()}
                  disabled={busy || isOptedOut}
                  title={isOptedOut ? optOutTooltip : 'Manually update address with pincode check'}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-50 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
                >
                  <MapPin className="w-3.5 h-3.5 text-blue-600" />
                  Update Address
                </button>
                <button
                  type="button"
                  onClick={() => triggerManualAction('prepaid', { mode: 'prepaid' })}
                  disabled={busy || isOptedOut}
                  title={isOptedOut ? optOutTooltip : 'Switch COD to prepaid'}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-50 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
                >
                  Switch Prepaid
                </button>
                <button
                  type="button"
                  onClick={() => triggerManualAction('rto', { reason: 'ops_confirmed_rto' })}
                  disabled={busy}
                  className="rounded-md border border-rose-300 bg-rose-50 text-rose-700 px-2.5 py-1 hover:bg-rose-100 cursor-pointer"
                >
                  Mark RTO
                </button>
                {ship.payment_link && (
                  <span className="text-emerald-700 font-mono truncate">Link: {ship.payment_link}</span>
                )}
              </div>
            </div>
          </div>

          {/* Per-Shipment Timeline & Write-Back Ledger */}
          <div className="lg:col-span-5 space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                <Clock className="w-4 h-4 text-emerald-600" />
                Per-Shipment Event Timeline
              </h3>
              <ol className="mt-3 space-y-2.5 max-h-[300px] overflow-y-auto pr-1">
                {timeline.map((ev) => (
                  <li key={ev.id} className="border-l-2 border-emerald-500 pl-3 py-0.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-mono font-semibold text-slate-800">{ev.event_type}</span>
                      <span className="text-[10px] text-slate-400">{new Date(ev.created_at).toLocaleTimeString()}</span>
                    </div>
                    <p className="text-xs text-slate-600 mt-0.5">{showMasked ? ev.masked_detail || ev.detail : ev.detail}</p>
                  </li>
                ))}
              </ol>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                <ShieldAlert className="w-4 h-4 text-blue-600" />
                Idempotent TMS Write-Back Ledger
              </h3>
              {writeback_jobs.length === 0 ? (
                <p className="text-xs text-slate-500 mt-2">No TMS write-backs triggered yet.</p>
              ) : (
                <div className="mt-2 space-y-2">
                  {writeback_jobs.map((j) => (
                    <div key={j.id} className="rounded-lg bg-slate-50 border border-slate-200 p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-800">{j.action_type}</span>
                        <span
                          className={`px-2 py-0.5 rounded-full font-medium ${
                            j.status === 'CONFIRMED' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                          }`}
                        >
                          {j.status} (attempts: {j.attempts})
                        </span>
                      </div>
                      <div className="font-mono text-[11px] text-slate-500 mt-1 truncate">Key: {j.idempotency_key}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </aside>

      {/* Voice Call Dialog */}
      <dialog ref={voiceDialogRef} aria-labelledby="voice-dialog-title" className="rounded-2xl p-0 max-w-md w-full shadow-xl border border-slate-200 m-auto">
        <div className="p-5 bg-white">
          <h1 id="voice-dialog-title" className="text-base font-bold text-slate-900 flex items-center gap-2">
            <PhoneCall className="w-5 h-5 text-indigo-600" />
            Outbound AI Voice Call (Non-Responder Fallback)
          </h1>
          {voiceScript && (
            <div className="mt-3 space-y-3">
              <div className="rounded-xl bg-indigo-50 border border-indigo-200 p-3 text-sm text-indigo-950">
                <div className="text-[11px] font-semibold uppercase text-indigo-600 mb-1">TTS Script ({voiceScript.tts_lang})</div>
                {voiceScript.script}
              </div>
              <div className="space-y-2">
                <div className="text-xs font-medium text-slate-600">Simulate Customer DTMF Keypress:</div>
                <div className="grid grid-cols-1 gap-2">
                  {voiceScript.options.map((opt) => (
                    <button
                      key={opt.digit}
                      type="button"
                      onClick={() => submitVoiceDigit(opt.digit)}
                      disabled={busy}
                      className="text-left rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-indigo-50 hover:border-indigo-300 cursor-pointer"
                    >
                      Press <strong>{opt.digit}</strong> — {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
          <form method="dialog" className="mt-4 flex justify-end">
            <button
              value="cancel"
              autoFocus
              onClick={() => {
                if ('speechSynthesis' in window) window.speechSynthesis.cancel()
              }}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              Hang Up / Close
            </button>
          </form>
        </div>
      </dialog>

      {/* Manual Reattempt Modal */}
      <dialog ref={reattemptDialogRef} aria-labelledby="reattempt-modal-title" className="rounded-2xl p-0 max-w-sm w-full shadow-xl border border-slate-200 m-auto">
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            const ok = await triggerManualAction('reattempt', {
              date: reattemptDate,
              slot: reattemptSlot,
              note: `Manual Ops reschedule ${reattemptDate} ${reattemptSlot}`,
            })
            if (ok) reattemptDialogRef.current?.close()
          }}
          className="p-5 bg-white space-y-3"
        >
          <h1 id="reattempt-modal-title" className="text-base font-bold text-slate-900">Manual Reschedule Reattempt</h1>
          <p className="text-xs text-slate-500">IST window: today to +3 days (excluding Sundays).</p>
          <label className="block text-xs">
            <span className="text-slate-600 font-medium">Delivery Date</span>
            <input
              type="date"
              required
              min={todayStr}
              max={maxDateStr}
              value={reattemptDate}
              onChange={(e) => setReattemptDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </label>
          <label className="block text-xs">
            <span className="text-slate-600 font-medium">Slot</span>
            <select
              value={reattemptSlot}
              onChange={(e) => setReattemptSlot(e.target.value as 'morning' | 'afternoon' | 'evening')}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
            >
              <option value="morning">Morning</option>
              <option value="afternoon">Afternoon</option>
              <option value="evening">Evening</option>
            </select>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => reattemptDialogRef.current?.close()} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs">Cancel</button>
            <button type="submit" disabled={busy} className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white">Save Reattempt</button>
          </div>
        </form>
      </dialog>

      {/* Manual Address Modal */}
      <dialog ref={addressDialogRef} aria-labelledby="address-modal-title" className="rounded-2xl p-0 max-w-md w-full shadow-xl border border-slate-200 m-auto">
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            const ok = await triggerManualAction('address_update', addrForm)
            if (ok) addressDialogRef.current?.close()
          }}
          className="p-5 bg-white space-y-3"
        >
          <h1 id="address-modal-title" className="text-base font-bold text-slate-900">Manual Address Update (with Pincode Check)</h1>
          <label className="block text-xs">
            <span className="text-slate-600 font-medium">Address Line 1</span>
            <input
              type="text"
              required
              value={addrForm.line1}
              onChange={(e) => setAddrForm({ ...addrForm, line1: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs">
              <span className="text-slate-600 font-medium">Landmark</span>
              <input
                type="text"
                required
                value={addrForm.landmark}
                onChange={(e) => setAddrForm({ ...addrForm, landmark: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </label>
            <label className="block text-xs">
              <span className="text-slate-600 font-medium">City</span>
              <input
                type="text"
                required
                value={addrForm.city}
                onChange={(e) => setAddrForm({ ...addrForm, city: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </label>
          </div>
          <div className="flex items-end gap-2">
            <label className="block text-xs flex-1">
              <span className="text-slate-600 font-medium">6-Digit Pincode</span>
              <input
                type="text"
                required
                value={addrForm.pincode}
                onChange={(e) => {
                  setAddrForm({ ...addrForm, pincode: e.target.value })
                  setPinStatus(null)
                }}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-mono"
              />
            </label>
            <button
              type="button"
              onClick={verifyPincodeInModal}
              className="rounded-lg border border-blue-300 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800 hover:bg-blue-100 cursor-pointer"
            >
              Check Serviceability
            </button>
          </div>
          {pinStatus && (
            <div className={`text-xs font-medium ${pinStatus.ok ? 'text-emerald-700' : 'text-rose-700'}`}>
              {pinStatus.msg}
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => addressDialogRef.current?.close()} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs">Cancel</button>
            <button type="submit" disabled={busy} className="rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-semibold text-white">Update Address</button>
          </div>
        </form>
      </dialog>
    </div>
  )
}
