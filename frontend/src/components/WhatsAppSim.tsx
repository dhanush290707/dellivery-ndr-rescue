import React, { useState } from 'react'
import { ConversationDetail, ConversationSummary } from '../types'
import { StatusBadge } from './StatusBadge'
import { Bell, CheckCheck, ExternalLink, PhoneCall, Plus, Search, Send, ShieldBan } from 'lucide-react'

interface Props {
  tmsKey: string
  items: ConversationSummary[]
  selectedId: string | null
  detail: ConversationDetail | null
  onSelect: (id: string) => void
  onRefresh: () => void
  onCreated: (id: string) => void
  onOpenInOps: (id: string) => void
}

export const WhatsAppSim: React.FC<Props> = ({
  tmsKey,
  items,
  selectedId,
  detail,
  onSelect,
  onRefresh,
  onCreated,
  onOpenInOps,
}) => {
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [newReason, setNewReason] = useState('ADDRESS_ISSUE')
  const [newLang, setNewLang] = useState('hinglish')
  const [creating, setCreating] = useState(false)
  const [threadSearch, setThreadSearch] = useState('')
  const [voiceCard, setVoiceCard] = useState<{
    script: string
    tts_lang: string
    options: Array<{ digit: string; label: string }>
  } | null>(null)

  const isOptedOut = Boolean(detail && (detail.shipment.opted_out || detail.conversation.state === 'OPTED_OUT'))
  const optOutTooltip = 'Disabled: Customer opted out via STOP'

  const filteredItems = items.filter((item) => {
    const q = threadSearch.trim().toLowerCase()
    if (!q) return true
    return (
      item.awb.toLowerCase().includes(q) ||
      item.brand.toLowerCase().includes(q) ||
      item.customer_name.toLowerCase().includes(q) ||
      item.conversation_state.toLowerCase().includes(q)
    )
  })

  const handleSend = async (textToSend?: string) => {
    const msg = (textToSend ?? input).trim()
    if (!msg || !selectedId || isOptedOut) return
    setSending(true)
    if (!textToSend) setInput('')
    try {
      await fetch(`/api/chat/conversations/${selectedId}/messages`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: msg }),
      })
      onRefresh()
    } finally {
      setSending(false)
    }
  }

  const createLiveNdr = async () => {
    setCreating(true)
    try {
      const res = await fetch('/api/chat/sandbox/ndr', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tms_api_key: tmsKey || undefined,
          reason_code: newReason,
          language: newLang,
          customer_name: 'Priya Nair',
        }),
      })
      if (res.ok) {
        const data = await res.json()
        setVoiceCard(null)
        onCreated(data.conversation_id)
      }
    } finally {
      setCreating(false)
    }
  }

  const triggerReminder = async () => {
    if (!selectedId || isOptedOut) return
    setSending(true)
    try {
      await fetch(`/api/chat/conversations/${selectedId}/remind`, { method: 'POST' })
      onRefresh()
    } finally {
      setSending(false)
    }
  }

  const triggerVoiceFallback = async () => {
    if (!selectedId || isOptedOut) return
    const res = await fetch(`/api/chat/conversations/${selectedId}/voice-script`)
    if (res.ok) {
      const data = await res.json()
      setVoiceCard(data)
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel()
        const utter = new SpeechSynthesisUtterance(data.script)
        utter.lang = data.tts_lang || 'en-IN'
        window.speechSynthesis.speak(utter)
      }
    }
  }

  const submitVoiceDigit = async (digit: string) => {
    if (!selectedId) return
    setSending(true)
    try {
      await fetch(`/api/chat/conversations/${selectedId}/voice-dtmf`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ digit }),
      })
      if ('speechSynthesis' in window) window.speechSynthesis.cancel()
      setVoiceCard(null)
      onRefresh()
    } finally {
      setSending(false)
    }
  }

  const quickChips = [
    { label: 'Parso subah bhej do', text: 'Parso subah bhej do' },
    {
      label: 'Valid Address (411028)',
      text: 'Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 411028',
    },
    {
      label: 'Invalid Pincode (41102)',
      text: 'Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102',
    },
    { label: 'Haan sahi hai', text: 'Haan sahi hai' },
    { label: 'Hi, when will my order arrive?', text: 'Hi, when will my order arrive?' },
    { label: 'Discount do toh le lunga', text: 'Discount do toh le lunga' },
    { label: 'STOP', text: 'STOP' },
    { label: 'நாளை மாலை வாருங்கள்', text: 'நாளை மாலை வாருங்கள்' },
  ]

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Left: Create / Pick Customer Thread */}
      <div className="lg:col-span-4 space-y-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
            <Plus className="w-4 h-4 text-emerald-600" />
            Spawn Fresh Sandbox NDR
          </h3>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={newReason}
              onChange={(e) => setNewReason(e.target.value)}
              aria-label="NDR reason"
              className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs bg-white"
            >
              <option value="CUSTOMER_NOT_REACHABLE">CUSTOMER_NOT_REACHABLE</option>
              <option value="ADDRESS_ISSUE">ADDRESS_ISSUE</option>
              <option value="FUTURE_DELIVERY_REQUESTED">FUTURE_DELIVERY_REQUESTED</option>
              <option value="CUSTOMER_REFUSED">CUSTOMER_REFUSED</option>
              <option value="COD_NOT_READY">COD_NOT_READY</option>
            </select>
            <select
              value={newLang}
              onChange={(e) => setNewLang(e.target.value)}
              aria-label="Preferred language"
              className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs bg-white"
            >
              <option value="en">English (en)</option>
              <option value="hinglish">Hinglish</option>
              <option value="hi">Hindi (hi)</option>
              <option value="ta">Tamil (ta)</option>
            </select>
          </div>
          <button
            type="button"
            onClick={createLiveNdr}
            disabled={creating || !tmsKey}
            className="w-full rounded-lg bg-emerald-600 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
          >
            {creating ? 'Creating...' : tmsKey ? 'Create Live NDR & Start Chat' : 'Provision Tenant Key in Ops Tab First'}
          </button>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-xs">
          <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 space-y-2">
            <div className="text-xs font-semibold text-slate-600">
              Active Customer Chats ({filteredItems.length})
            </div>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
              <input
                type="search"
                value={threadSearch}
                onChange={(e) => setThreadSearch(e.target.value)}
                placeholder="Filter AWB, brand, state..."
                className="w-full rounded-lg border border-slate-300 bg-white pl-8 pr-2.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
          </div>
          <div className="divide-y divide-slate-100 max-h-[380px] overflow-y-auto">
            {filteredItems.map((item) => (
              <button
                key={item.conversation_id}
                type="button"
                onClick={() => {
                  setVoiceCard(null)
                  onSelect(item.conversation_id)
                }}
                className={`w-full text-left px-3.5 py-2.5 hover:bg-slate-50 cursor-pointer ${
                  item.conversation_id === selectedId ? 'bg-emerald-50 border-l-4 border-emerald-600' : ''
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-xs text-slate-900">{item.brand}</span>
                  <span className="text-[10px] font-mono text-slate-500">{item.language.toUpperCase()}</span>
                </div>
                <div className="text-[11px] font-mono text-slate-500 mt-0.5">{item.awb}</div>
                <div className="mt-1">
                  <StatusBadge state={item.conversation_state} />
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Right: WhatsApp Mobile Chat Frame */}
      <div className="lg:col-span-8 flex flex-col rounded-2xl border border-slate-300 bg-white shadow-sm overflow-hidden min-h-[580px]">
        {/* WhatsApp Header */}
        <div className="bg-[#075E54] text-white px-4 py-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-emerald-500 flex items-center justify-center font-bold text-sm">D</div>
            <div>
              <div className="text-sm font-semibold flex items-center gap-2">
                Dellivery Support {detail ? `(${detail.shipment.brand})` : ''}
                {detail && <StatusBadge state={detail.conversation.state} />}
              </div>
              <div className="text-[11px] text-emerald-100">
                {detail ? `AWB: ${detail.shipment.awb} • ${detail.shipment.status}` : 'Select or spawn a chat'}
              </div>
            </div>
          </div>

          {detail && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={triggerReminder}
                disabled={sending || isOptedOut}
                title={isOptedOut ? optOutTooltip : 'Simulate no reply & trigger 1 reminder'}
                className="inline-flex items-center gap-1 rounded-lg bg-white/15 hover:bg-white/25 px-2.5 py-1 text-[11px] font-medium disabled:opacity-45 cursor-pointer"
              >
                <Bell className="w-3.5 h-3.5" />
                {detail.conversation.reminder_sent ? 'Escalate' : 'Trigger Reminder'}
              </button>
              <button
                type="button"
                onClick={triggerVoiceFallback}
                disabled={sending || isOptedOut}
                title={isOptedOut ? optOutTooltip : 'Trigger Outbound Voice Fallback (Bonus)'}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-500 hover:bg-indigo-600 px-2.5 py-1 text-[11px] font-medium disabled:opacity-45 cursor-pointer"
              >
                <PhoneCall className="w-3.5 h-3.5" />
                Voice Fallback
              </button>
              <button
                type="button"
                onClick={() => onOpenInOps(detail.conversation.id)}
                className="inline-flex items-center gap-1 rounded-lg bg-white/15 hover:bg-white/25 px-2.5 py-1 text-[11px] font-medium cursor-pointer"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                Ops Drawer
              </button>
            </div>
          )}
        </div>

        {/* Inline Voice Call Player Card (Bonus) */}
        {voiceCard && (
          <div className="bg-indigo-50 border-b border-indigo-200 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="text-xs font-bold text-indigo-950 flex items-center gap-1.5">
                <PhoneCall className="w-4 h-4 text-indigo-600" />
                Outbound Voice Call Active ({voiceCard.tts_lang})
              </div>
              <button
                type="button"
                onClick={() => {
                  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
                  setVoiceCard(null)
                }}
                className="text-xs text-indigo-700 hover:underline cursor-pointer"
              >
                Hang Up
              </button>
            </div>
            <p className="text-xs text-indigo-900 bg-white rounded-lg border border-indigo-200 p-2.5">{voiceCard.script}</p>
            <div className="flex flex-wrap gap-2">
              {voiceCard.options.map((opt) => (
                <button
                  key={opt.digit}
                  type="button"
                  onClick={() => submitVoiceDigit(opt.digit)}
                  disabled={sending}
                  className="rounded-lg border border-indigo-300 bg-white px-3 py-1 text-xs font-medium text-indigo-900 hover:bg-indigo-100 cursor-pointer"
                >
                  Press <strong>{opt.digit}</strong>: {opt.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {isOptedOut && (
          <div className="bg-rose-50 border-b border-rose-200 px-4 py-2 flex items-center gap-2 text-xs text-rose-800 font-medium">
            <ShieldBan className="w-4 h-4 text-rose-600 shrink-0" />
            {optOutTooltip} — further messaging is blocked.
          </div>
        )}

        {/* Chat Bubbles */}
        <div className="flex-1 p-4 space-y-2.5 overflow-y-auto bg-[#efeae2]">
          {!detail ? (
            <div className="h-full flex items-center justify-center text-sm text-slate-500">
              Select an NDR thread on the left to simulate the customer WhatsApp conversation.
            </div>
          ) : (
            detail.messages.map((m) => {
              const isCustomer = m.sender === 'customer'
              return (
                <div key={m.id} className={`flex ${isCustomer ? 'justify-end' : 'justify-start'}`}>
                  <div
                    className={`max-w-[78%] rounded-xl px-3.5 py-2 text-sm shadow-xs ${
                      isCustomer ? 'bg-[#d9fdd3] text-slate-900 rounded-tr-none' : 'bg-white text-slate-900 rounded-tl-none'
                    }`}
                  >
                    <div className="whitespace-pre-wrap">{m.text}</div>
                    <div className="flex items-center justify-end gap-1 mt-1 text-[10px] text-slate-500">
                      <span>{new Date(m.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                      {isCustomer && <CheckCheck className="w-3 h-3 text-sky-600" />}
                    </div>
                  </div>
                </div>
              )
            })
          )}
        </div>

        {/* Quick Test Chips */}
        {detail && (
          <div className="px-3 py-2 bg-slate-50 border-t border-slate-200 flex flex-wrap gap-1.5">
            {quickChips.map((chip) => (
              <button
                key={chip.label}
                type="button"
                disabled={sending || isOptedOut}
                title={isOptedOut ? optOutTooltip : chip.text}
                onClick={() => handleSend(chip.text)}
                className="rounded-full border border-slate-300 bg-white px-2.5 py-0.5 text-[11px] text-slate-700 hover:bg-emerald-50 hover:border-emerald-300 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
              >
                {chip.label}
              </button>
            ))}
          </div>
        )}

        {/* Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            handleSend()
          }}
          className="p-3 bg-[#f0f2f5] border-t border-slate-200 flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={!detail || sending || isOptedOut}
            placeholder={isOptedOut ? optOutTooltip : 'Reply as customer in English, Hinglish, हिन्दी, or தமிழ்...'}
            className="flex-1 rounded-full bg-white border border-slate-300 px-4 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-600 disabled:bg-slate-100"
          />
          <button
            type="submit"
            disabled={!detail || sending || isOptedOut || !input.trim()}
            aria-label="Send message"
            className="rounded-full bg-[#075E54] text-white p-2.5 hover:bg-[#064e46] disabled:opacity-50 cursor-pointer"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>
      </div>
    </div>
  )
}
