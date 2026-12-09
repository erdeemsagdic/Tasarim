import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { Alert, Button, Input, PageHeader, Textarea } from './ui'

const STRICTNESS = {
  low: ['Düşük', 'Yalnızca kesin ihlaller engellenir: uzun hazır kod veya "Cevap: …" kalıbı. En hızlı, en serbest.'],
  medium: ['Orta (önerilen)', 'Ek olarak, soruda verilmeyen hesaplanmış sayısal sonuçlar engellenir; şüpheli yanıtlar hakem modelle denetlenir. Formül hatırlatmaya izin verilir.'],
  high: ['Yüksek', 'Tüm yanıtlar hakem modelle denetlenir; kod/türetme örnekleri en fazla 3 satır. En sıkı, en yavaş.'],
}

export default function CourseSettings({ course, onSaved }) {
  const [policy, setPolicy] = useState(course.policy)
  const [msg, setMsg] = useState({})
  const [problems, setProblems] = useState([])
  const [p, setP] = useState({ title: '', problem_text: '', solution_text: '' })

  const loadProblems = useCallback(() => api.protectedProblems(course.id).then(setProblems), [course.id])
  useEffect(() => { loadProblems() }, [loadProblems])

  async function savePolicy(e) {
    e.preventDefault()
    try { await api.updatePolicy(course.id, policy); setMsg({ ok: 'Ayarlar kaydedildi.' }); onSaved() }
    catch (err) { setMsg({ err: err.message }) }
  }

  async function addProblem(e) {
    e.preventDefault()
    try {
      await api.addProtected(course.id, p)
      setP({ title: '', problem_text: '', solution_text: '' })
      await loadProblems()
    } catch (err) { setMsg({ err: err.message }) }
  }

  return (
    <div className="flex-1 flex flex-col min-h-0">
      <PageHeader title="Ders ayarları" subtitle={course.name} />
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-3xl">
        <section className="bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="font-semibold mb-1">Katılım kodu</h2>
          <p className="text-sm text-slate-500 mb-3">Öğrenciler bu kodla derse katılır.</p>
          <div className="flex items-center gap-3">
            <code className="text-2xl tracking-widest font-bold bg-slate-100 px-4 py-2 rounded-lg">{course.join_code}</code>
            <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(course.join_code)}>Kopyala</Button>
          </div>
        </section>

        <form onSubmit={savePolicy} className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div>
            <h2 className="font-semibold">Pedagojik politika</h2>
            <p className="text-sm text-slate-500">Asistanın bu derste ne kadar sıkı denetleneceğini belirler.</p>
          </div>
          <div className="space-y-2">
            {Object.entries(STRICTNESS).map(([k, [label, desc]]) => (
              <label key={k} className={`flex gap-3 p-3 rounded-lg border cursor-pointer ${policy.strictness === k ? 'border-blue-400 bg-blue-50' : 'border-slate-200'}`}>
                <input type="radio" checked={policy.strictness === k} onChange={() => setPolicy({ ...policy, strictness: k })} />
                <span><span className="font-medium text-sm">{label}</span><span className="block text-xs text-slate-500">{desc}</span></span>
              </label>
            ))}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={policy.allow_illustrative_snippets}
              onChange={e => setPolicy({ ...policy, allow_illustrative_snippets: e.target.checked })} />
            Kavram açıklarken kısa örnek kod/formül gösterilebilir
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={policy.web_support ?? true}
              onChange={e => setPolicy({ ...policy, web_support: e.target.checked })} />
            <span>Kavram sorularında ders materyalini web kaynaklarıyla destekle
              <span className="block text-xs text-slate-500">Problem çözümünde web kullanılmaz (hazır çözüm sızıntısını önlemek için). Kaynak bağlantıları yanıtın altında gösterilir.</span></span>
          </label>
          <Input label="Örnek kod/türetme için en fazla satır" type="number" min={0} max={30}
            value={policy.max_snippet_lines} onChange={e => setPolicy({ ...policy, max_snippet_lines: Number(e.target.value) })} />
          <Textarea label="Asistana not (isteğe bağlı)" rows={2} value={policy.instructor_note}
            placeholder="ör. Öğrencilerin çözümlerinde sözde kod kullanmasını teşvik et."
            onChange={e => setPolicy({ ...policy, instructor_note: e.target.value })} />
          <Alert kind="ok">{msg.ok}</Alert><Alert>{msg.err}</Alert>
          <Button>Kaydet</Button>
        </form>

        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <div>
            <h2 className="font-semibold">Korunan problemler</h2>
            <p className="text-sm text-slate-500">Ödev/sınav sorularını ve referans çözümlerini girin. Çözümler öğrencilere
              gösterilmez; asistanın yanıtı bu çözümlere fazla benzerse yanıt engellenir.</p>
          </div>
          {problems.map(x => (
            <div key={x.id} className="flex items-start gap-3 text-sm border border-slate-200 rounded-lg p-3">
              <div className="flex-1 min-w-0"><div className="font-medium">{x.title}</div>
                <div className="text-slate-500 line-clamp-2">{x.problem_text}</div></div>
              <Button variant="danger" className="!px-2 !py-1"
                onClick={async () => { await api.deleteProtected(x.id); loadProblems() }}>Sil</Button>
            </div>
          ))}
          <form onSubmit={addProblem} className="space-y-3 border-t border-slate-200 pt-4">
            <Input label="Başlık" value={p.title} onChange={e => setP({ ...p, title: e.target.value })} required />
            <Textarea label="Soru metni" rows={3} value={p.problem_text} onChange={e => setP({ ...p, problem_text: e.target.value })} required minLength={5} />
            <Textarea label="Referans çözüm (gizli)" rows={4} value={p.solution_text} onChange={e => setP({ ...p, solution_text: e.target.value })} required minLength={5} />
            <Button variant="secondary">+ Problem ekle</Button>
          </form>
        </section>
      </div>
    </div>
  )
}
