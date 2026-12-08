import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Alert, Button, PageHeader } from './ui'

const STATUS = {
  processing: ['İşleniyor…', 'bg-amber-50 text-amber-700'],
  ready: ['Hazır', 'bg-green-50 text-green-700'],
  failed: ['Hata', 'bg-red-50 text-red-700'],
}

export default function MaterialsView({ course, user }) {
  const [docs, setDocs] = useState([])
  const [visibility, setVisibility] = useState(course.is_instructor ? 'course' : 'private')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const fileRef = useRef(null)

  const load = useCallback(() => api.documents(course.id).then(setDocs).catch(e => setError(e.message)), [course.id])
  useEffect(() => { load() }, [load])

  // İşlenen doküman varken durumu birkaç saniyede bir yenile
  useEffect(() => {
    if (!docs.some(d => d.status === 'processing')) return
    const t = setTimeout(load, 2500)
    return () => clearTimeout(t)
  }, [docs, load])

  async function upload(e) {
    const files = [...e.target.files]
    if (!files.length) return
    setError(''); setBusy(true)
    try {
      for (const f of files) await api.uploadDocument(course.id, f, visibility)
      await load()
    } catch (err) { setError(err.message) } finally { setBusy(false); e.target.value = '' }
  }

  async function remove(d) {
    if (!confirm(`"${d.file_name}" silinsin mi?`)) return
    try { await api.deleteDocument(d.id); await load() } catch (err) { setError(err.message) }
  }

  const canDelete = (d) => d.owner_id === user.id || (course.is_instructor && d.visibility === 'course')

  return (
    <div className="flex-1 flex flex-col min-h-0">
      <PageHeader title="Ders materyalleri" subtitle={course.name}>
        {course.is_instructor && (
          <select value={visibility} onChange={e => setVisibility(e.target.value)}
            className="text-sm border border-slate-300 rounded-lg px-2">
            <option value="course">Derste paylaş</option>
            <option value="private">Yalnızca ben</option>
          </select>
        )}
        <input ref={fileRef} type="file" accept="application/pdf,.pdf" multiple hidden onChange={upload} />
        <Button onClick={() => fileRef.current.click()} disabled={busy}>{busy ? 'Yükleniyor…' : '+ PDF yükle'}</Button>
      </PageHeader>
      <div className="flex-1 overflow-y-auto p-6 space-y-3">
        <Alert>{error}</Alert>
        {!course.is_instructor && (
          <p className="text-sm text-slate-500">Yüklediğin materyaller yalnızca sana görünür ve asistan sorularını yanıtlarken
            bunları da kullanır. Öğretim elemanının paylaştığı materyaller herkese açıktır.</p>
        )}
        {docs.length === 0 && <p className="text-sm text-slate-400">Henüz materyal yok.</p>}
        <ul className="divide-y divide-slate-200 bg-white rounded-xl border border-slate-200">
          {docs.map(d => {
            const [label, cls] = STATUS[d.status] || [d.status, '']
            return (
              <li key={d.id} className="px-4 py-3 flex items-center gap-3">
                <span className="text-xl">📄</span>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium truncate">{d.file_name}</div>
                  <div className="text-xs text-slate-500">
                    {d.visibility === 'course' ? 'Derste paylaşılan' : 'Kişisel'}
                    {d.status === 'ready' && ` · ${d.chunk_count} parça`}
                    {d.error && <span className="text-red-600"> · {d.error}</span>}
                  </div>
                </div>
                <span className={`text-xs px-2 py-0.5 rounded-full ${cls}`}>{label}</span>
                {canDelete(d) && <Button variant="danger" className="!px-2 !py-1" onClick={() => remove(d)}>Sil</Button>}
              </li>
            )
          })}
        </ul>
      </div>
    </div>
  )
}
