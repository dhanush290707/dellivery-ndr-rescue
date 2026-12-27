import React, { useEffect, useRef, useState } from 'react'
import { BrandConfigItem } from '../types'
import { CheckCircle2, Plus, Save, Sliders, X } from 'lucide-react'

const ACTION_LABELS: Record<string, string> = {
  reattempt: 'Schedule Reattempt',
  address_update: 'Address Correction',
  prepaid: 'Switch to Prepaid',
  rto: 'Confirm RTO',
}

const LANG_OPTIONS = [
  { code: 'en', label: 'English' },
  { code: 'hinglish', label: 'Hinglish' },
  { code: 'hi', label: 'Hindi (हिन्दी)' },
  { code: 'ta', label: 'Tamil (தமிழ்)' },
]

function normalizeBrand(b: BrandConfigItem): string {
  return JSON.stringify({
    brand_name: b.brand_name,
    tone: b.tone,
    allowed_actions: [...b.allowed_actions].sort(),
    supported_languages: [...b.supported_languages].sort(),
    max_reminders: b.max_reminders,
    custom_instructions: b.custom_instructions || '',
  })
}

export const BrandConfigPanel: React.FC = () => {
  const [brands, setBrands] = useState<BrandConfigItem[]>([])
  const [savedSnapshots, setSavedSnapshots] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [newBrand, setNewBrand] = useState({ brand_name: '', tone: 'warm_professional' })
  const addDialogRef = useRef<HTMLDialogElement>(null)

  const load = async () => {
    const res = await fetch('/api/ops/brands')
    if (res.ok) {
      const data = await res.json()
      const items: BrandConfigItem[] = data.items || []
      setBrands(items)
      const snaps: Record<string, string> = {}
      for (const item of items) snaps[item.brand_name] = normalizeBrand(item)
      setSavedSnapshots(snaps)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const showToast = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(null), 2600)
  }

  const saveBrand = async (b: BrandConfigItem) => {
    setSaving(b.brand_name)
    try {
      const res = await fetch(`/api/ops/brands/${encodeURIComponent(b.brand_name)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(b),
      })
      if (res.ok) {
        setSavedSnapshots((prev) => ({ ...prev, [b.brand_name]: normalizeBrand(b) }))
        showToast(`Saved policy for ${b.brand_name}`)
      }
    } finally {
      setSaving(null)
    }
  }

  const updateLocal = (name: string, patch: Partial<BrandConfigItem>) => {
    setBrands((prev) => prev.map((b) => (b.brand_name === name ? { ...b, ...patch } : b)))
  }

  const handleCreateBrand = async (e: React.FormEvent) => {
    e.preventDefault()
    const clean = newBrand.brand_name.trim()
    if (!clean) return
    const payload: BrandConfigItem = {
      brand_name: clean,
      tone: newBrand.tone,
      allowed_actions: ['reattempt', 'address_update', 'prepaid', 'rto'],
      supported_languages: ['en', 'hinglish', 'hi', 'ta'],
      max_reminders: 1,
      custom_instructions: '',
    }
    const res = await fetch(`/api/ops/brands/${encodeURIComponent(clean)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (res.ok) {
      addDialogRef.current?.close()
      setNewBrand({ brand_name: '', tone: 'warm_professional' })
      await load()
      showToast(`Added brand ${clean}`)
    }
  }

  return (
    <div className="space-y-4">
      {toast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 inline-flex items-center gap-2 rounded-xl bg-slate-900 text-white px-4 py-2.5 text-sm shadow-lg"
        >
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          {toast}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Sliders className="w-4 h-4 text-emerald-600" />
            Per-Brand Policy &amp; Tone Configuration (G2)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Configure allowed recovery actions, tone, and supported languages enforced live by the conversation agent.
          </p>
        </div>
        <button
          type="button"
          onClick={() => addDialogRef.current?.showModal()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          Add Brand
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {brands.map((b) => {
          const isDirty = savedSnapshots[b.brand_name] !== undefined && normalizeBrand(b) !== savedSnapshots[b.brand_name]
          return (
            <div
              key={b.brand_name}
              className={`rounded-xl border bg-white p-4 shadow-xs space-y-3 transition-colors ${
                isDirty ? 'border-amber-300 ring-1 ring-amber-200' : 'border-slate-200'
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <h3 className="font-semibold text-slate-900">{b.brand_name}</h3>
                  {isDirty && (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                      Unsaved
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => saveBrand(b)}
                  disabled={saving === b.brand_name}
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1 text-xs font-medium cursor-pointer transition-colors ${
                    isDirty
                      ? 'bg-amber-500 text-slate-950 hover:bg-amber-600 font-semibold'
                      : 'bg-emerald-600 text-white hover:bg-emerald-700'
                  }`}
                >
                  <Save className="w-3.5 h-3.5" />
                  {saving === b.brand_name ? 'Saving...' : isDirty ? 'Save Changes' : 'Save'}
                </button>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <label className="block">
                  <span className="text-slate-500 font-medium">Tone</span>
                  <select
                    value={b.tone}
                    onChange={(e) => updateLocal(b.brand_name, { tone: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 bg-white"
                  >
                    <option value="warm_professional">Warm Professional</option>
                    <option value="friendly">Friendly</option>
                    <option value="casual_friendly">Casual Friendly</option>
                    <option value="energetic_friendly">Energetic Friendly</option>
                  </select>
                </label>
                <label className="block">
                  <span className="text-slate-500 font-medium">Max Reminders</span>
                  <input
                    type="number"
                    min={0}
                    max={2}
                    value={b.max_reminders}
                    onChange={(e) => updateLocal(b.brand_name, { max_reminders: Number(e.target.value) })}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5"
                  />
                </label>
              </div>

              <div className="text-xs">
                <span className="text-slate-500 font-medium block mb-1.5">Allowed Actions</span>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(ACTION_LABELS).map(([act, label]) => {
                    const checked = b.allowed_actions.includes(act)
                    return (
                      <label
                        key={act}
                        className={`inline-flex items-center gap-1.5 border rounded-lg px-2.5 py-1 cursor-pointer ${
                          checked ? 'bg-emerald-50 border-emerald-200 text-emerald-900' : 'bg-slate-50 border-slate-200 text-slate-600'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...b.allowed_actions, act]
                              : b.allowed_actions.filter((x) => x !== act)
                            updateLocal(b.brand_name, { allowed_actions: next })
                          }}
                        />
                        <span>{label}</span>
                      </label>
                    )
                  })}
                </div>
              </div>

              <div className="text-xs">
                <span className="text-slate-500 font-medium block mb-1.5">Supported Languages</span>
                <div className="flex flex-wrap gap-1.5">
                  {LANG_OPTIONS.map((lang) => {
                    const active = b.supported_languages.includes(lang.code)
                    return (
                      <button
                        key={lang.code}
                        type="button"
                        onClick={() => {
                          const next = active
                            ? b.supported_languages.filter((x) => x !== lang.code)
                            : [...b.supported_languages, lang.code]
                          if (next.length > 0) updateLocal(b.brand_name, { supported_languages: next })
                        }}
                        className={`rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors ${
                          active
                            ? 'bg-slate-900 text-white border-slate-900'
                            : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-100'
                        }`}
                      >
                        {lang.label}
                      </button>
                    )
                  })}
                </div>
              </div>
            </div>
          )
        })}
      </div>

      {/* Add Brand Dialog */}
      <dialog ref={addDialogRef} aria-labelledby="add-brand-title" className="rounded-2xl p-0 max-w-md w-full shadow-xl border border-slate-200 m-auto">
        <form onSubmit={handleCreateBrand} className="p-5 bg-white space-y-4">
          <div className="flex items-center justify-between">
            <h1 id="add-brand-title" className="text-base font-bold text-slate-900">Add D2C Brand Policy</h1>
            <button
              type="button"
              onClick={() => addDialogRef.current?.close()}
              className="p-1 text-slate-400 hover:text-slate-700 rounded cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <label className="block text-xs">
            <span className="text-slate-600 font-medium">Brand Name</span>
            <input
              type="text"
              required
              autoFocus
              value={newBrand.brand_name}
              onChange={(e) => setNewBrand({ ...newBrand, brand_name: e.target.value })}
              placeholder="e.g. Minimalist"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs">
            <span className="text-slate-600 font-medium">Brand Tone</span>
            <select
              value={newBrand.tone}
              onChange={(e) => setNewBrand({ ...newBrand, tone: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="warm_professional">Warm Professional</option>
              <option value="friendly">Friendly</option>
              <option value="casual_friendly">Casual Friendly</option>
              <option value="energetic_friendly">Energetic Friendly</option>
            </select>
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => addDialogRef.current?.close()}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 cursor-pointer"
            >
              Create Brand
            </button>
          </div>
        </form>
      </dialog>
    </div>
  )
}
