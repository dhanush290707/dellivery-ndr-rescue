import { useCallback, useEffect, useState } from 'react'
import { ConversationDetail, ConversationSummary, OpsMetrics } from './types'
import { OpsDashboard } from './components/OpsDashboard'
import { ShipmentDetail } from './components/ShipmentDetail'
import { WhatsAppSim } from './components/WhatsAppSim'
import { BrandConfigPanel } from './components/BrandConfig'
import { EvalRunner } from './components/EvalRunner'
import { BarChart3, LayoutDashboard, MessageSquare, Sliders, Truck } from 'lucide-react'

type Tab = 'ops' | 'whatsapp' | 'brands' | 'eval'

export default function App() {
  const [tab, setTab] = useState<Tab>('ops')
  const [tmsKey, setTmsKey] = useState<string>(() => localStorage.getItem('dellivery_tms_key') || '')
  const [metrics, setMetrics] = useState<OpsMetrics | null>(null)
  const [items, setItems] = useState<ConversationSummary[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [detail, setDetail] = useState<ConversationDetail | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [filters, setFilters] = useState({
    status: '',
    reason_code: '',
    language: '',
    brand: '',
    search: '',
  })

  const updateKey = (k: string) => {
    setTmsKey(k)
    localStorage.setItem('dellivery_tms_key', k)
  }

  const refreshListAndMetrics = useCallback(async () => {
    const params = new URLSearchParams()
    if (filters.status) params.set('status', filters.status)
    if (filters.reason_code) params.set('reason_code', filters.reason_code)
    if (filters.language) params.set('language', filters.language)
    if (filters.brand) params.set('brand', filters.brand)
    if (filters.search) params.set('search', filters.search)

    const [mRes, cRes] = await Promise.all([
      fetch('/api/ops/metrics'),
      fetch(`/api/ops/conversations?${params.toString()}`),
    ])
    if (mRes.ok) setMetrics(await mRes.json())
    if (cRes.ok) {
      const data = await cRes.json()
      setItems(data.items || [])
    }
  }, [filters])

  const refreshDetail = useCallback(async (id: string | null) => {
    if (!id) {
      setDetail(null)
      return
    }
    const res = await fetch(`/api/ops/conversations/${id}`)
    if (res.ok) setDetail(await res.json())
  }, [])

  useEffect(() => {
    refreshListAndMetrics()
  }, [refreshListAndMetrics])

  useEffect(() => {
    refreshDetail(selectedId)
  }, [selectedId, refreshDetail])

  const refreshAll = async () => {
    await Promise.all([refreshListAndMetrics(), refreshDetail(selectedId)])
  }

  const syncWithKey = async (keyToUse: string) => {
    await fetch('/api/chat/sandbox/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tms_api_key: keyToUse, max_items: 12 }),
    })
    await refreshListAndMetrics()
  }

  const handleProvisionAndSync = async () => {
    setSyncing(true)
    try {
      let activeKey = tmsKey
      if (!activeKey) {
        const res = await fetch('/api/chat/sandbox/tenant', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: 'ops-console-demo' }),
        })
        if (res.ok) {
          const data = await res.json()
          activeKey = data.api_key
          updateKey(activeKey)
        }
      }
      if (activeKey) await syncWithKey(activeKey)
    } finally {
      setSyncing(false)
    }
  }

  const handleSyncOnly = async () => {
    if (!tmsKey) return
    setSyncing(true)
    try {
      await syncWithKey(tmsKey)
    } finally {
      setSyncing(false)
    }
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      <header className="bg-slate-900 text-white border-b border-slate-800">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500 flex items-center justify-center">
              <Truck className="w-5 h-5 text-slate-950" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight">Dellivery NDR Rescue</h1>
              <p className="text-[11px] text-slate-400">Multilingual WhatsApp Agent + Idempotent TMS Ops Console</p>
            </div>
          </div>
          <nav aria-label="Primary sections" className="flex flex-wrap gap-1.5">
            <NavTab active={tab === 'ops'} onClick={() => setTab('ops')} icon={<LayoutDashboard className="w-4 h-4" />} label="Ops Console" />
            <NavTab active={tab === 'whatsapp'} onClick={() => setTab('whatsapp')} icon={<MessageSquare className="w-4 h-4" />} label="WhatsApp Simulator" />
            <NavTab active={tab === 'brands'} onClick={() => setTab('brands')} icon={<Sliders className="w-4 h-4" />} label="Brand Config" />
            <NavTab active={tab === 'eval'} onClick={() => setTab('eval')} icon={<BarChart3 className="w-4 h-4" />} label="300-Case Eval" />
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-5 space-y-5">
        {tab === 'ops' && (
          <>
            <OpsDashboard
              metrics={metrics}
              items={items}
              selectedId={selectedId}
              onSelect={(id) => {
                setSelectedId(id)
                setDrawerOpen(true)
              }}
              filters={filters}
              onFilterChange={setFilters}
              tmsKey={tmsKey}
              onTmsKeyChange={updateKey}
              onProvisionAndSync={handleProvisionAndSync}
              onSyncOnly={handleSyncOnly}
              syncing={syncing}
            />
            {drawerOpen && (
              <ShipmentDetail
                detail={detail}
                onClose={() => setDrawerOpen(false)}
                onRefresh={refreshAll}
              />
            )}
          </>
        )}

        {tab === 'whatsapp' && (
          <WhatsAppSim
            tmsKey={tmsKey}
            items={items}
            selectedId={selectedId}
            detail={detail}
            onSelect={setSelectedId}
            onRefresh={refreshAll}
            onCreated={async (id) => {
              await refreshListAndMetrics()
              setSelectedId(id)
            }}
            onOpenInOps={(id) => {
              setSelectedId(id)
              setDrawerOpen(true)
              setTab('ops')
            }}
          />
        )}

        {tab === 'brands' && <BrandConfigPanel />}
        {tab === 'eval' && <EvalRunner />}
      </main>
    </div>
  )
}

const NavTab: React.FC<{ active: boolean; onClick: () => void; icon: React.ReactNode; label: string }> = ({
  active,
  onClick,
  icon,
  label,
}) => (
  <button
    type="button"
    onClick={onClick}
    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
      active ? 'bg-emerald-500 text-slate-950 font-semibold' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
    }`}
  >
    {icon}
    {label}
  </button>
)
