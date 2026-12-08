import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Alert, Button, PageHeader } from './ui'

const LEVELS = { 1: 'Kavramsal hatırlatma', 2: 'Yönlendirici soru', 3: 'Alt adımlara ayırma', 4: 'Güçlendirilmiş ipucu' }
const INTENTS = {
  concept: 'Kavram sorusu', problem: 'Problem çözme', answer_request: 'Doğrudan cevap talebi',
  solution_check: 'Çözüm kontrolü', off_topic: 'Genel', injection: 'Kural dışı istek',
}

// Basit biçimlendirme: ``` kod blokları, paragraflar ve [K1] kaynak etiketleri
function MessageBody({ text }) {
  const parts = text.split(/```[^\n]*\n?/)
  return (
    <div className="msg-body text-sm leading-relaxed">
      {parts.map((p, i) => i % 2 === 1
        ? <pre key={i}><code>{p.replace(/\n$/, '')}</code></pre>
        : p.split(/\n{2,}/).filter(Boolean).map((para, j) => (
          <p key={`${i}-${j}`} className="whitespace-pre-wrap">
            {para.split(/(\[K\d+\])/).map((seg, k) => /^\[K\d+\]$/.test(seg)
              ? <span key={k} className="text-[10px] align-super text-blue-600 font-semibold">{seg.slice(1, -1)}</span>
              : seg)}
          </p>
        )))}
    </div>
  )
}

function Sources({ sources: all }) {
  const [open, setOpen] = useState(null)
  if (!all?.length) return null
  // Aynı dosyanın aynı sayfasından gelen parçaları tek etikette göster
  const sources = []
  all.forEach((s, i) => {
    const prev = sources.find(x => x.file_name === s.file_name && x.page === s.page)
    if (prev) { prev.excerpt += ' … ' + s.excerpt; prev.ks.push(i + 1) }
    else sources.push({ ...s, ks: [i + 1] })
  })
  return (
    <div className="mt-2">
      <div className="flex flex-wrap gap-1.5">
        {sources.map((s, i) => (
          <button key={i} onClick={() => setOpen(open === i ? null : i)}
            className={`text-xs px-2 py-1 rounded-md border cursor-pointer ${open === i ? 'border-blue-400 bg-blue-50' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
            <span className="text-blue-600 font-semibold mr-1">{s.ks.map(k => `K${k}`).join(', ')}</span>{s.file_name} · s. {s.page}
          </button>
        ))}
      </div>
      {open !== null && (
        <blockquote className="mt-2 text-xs text-slate-600 bg-slate-50 border-l-2 border-blue-300 px-3 py-2 rounded">
          {sources[open].excerpt}…
        </blockquote>
      )}
    </div>
  )
}

function HintMeter({ level }) {
  if (!level) return null
  return (
    <span className="inline-flex items-center gap-1.5" title={`İpucu seviyesi: ${LEVELS[level]}`}>
      {[1, 2, 3, 4].map(n => <span key={n} className={`w-2 h-2 rounded-full ${n <= level ? 'bg-amber-500' : 'bg-slate-200'}`} />)}
      <span>İpucu {level}/4 · {LEVELS[level]}</span>
    </span>
  )
}

function Bubble({ m }) {
  if (m.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[75%] bg-blue-600 text-white rounded-2xl rounded-br-sm px-4 py-2">
          <MessageBody text={m.content} />
        </div>
      </div>
    )
  }
  return (
    <div className="flex gap-3">
      <div className="w-8 h-8 shrink-0 rounded-full bg-blue-100 grid place-items-center">🤖</div>
      <div className="max-w-[80%] min-w-0">
        <div className="bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-4 py-2.5 shadow-xs">
          <MessageBody text={m.content} />
          <Sources sources={m.sources} />
        </div>
        <div className="flex flex-wrap gap-3 mt-1 text-[11px] text-slate-400">
          {m.intent && <span>{INTENTS[m.intent] || m.intent}</span>}
          <HintMeter level={m.hint_level} />
          {(m.regenerations > 0 || m.fallback_used) &&
            <span title="Taslak yanıt cevap sızıntısı denetiminden geçemediği için yeniden düzenlendi">🛡️ Denetlendi ve düzenlendi</span>}
          {m.latency_ms > 0 && <span>{(m.latency_ms / 1000).toFixed(1)} sn</span>}
        </div>
      </div>
    </div>
  )
}

export default function ChatView({ course, sessionId, onSessionCreated, onSent }) {
  const [sid, setSid] = useState(sessionId)
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [checkMode, setCheckMode] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const endRef = useRef(null)

  useEffect(() => {
    if (sessionId === sid && messages.length) return  // az önce burada oluşturuldu
    setSid(sessionId); setError('')
    if (sessionId) api.messages(sessionId).then(setMessages).catch(e => setError(e.message))
    else setMessages([])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId])

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, pending])

  async function send(content, hint = false) {
    if (!content.trim() || pending) return
    setError(''); setPending(true)
    const optimistic = { id: `tmp-${Date.now()}`, role: 'user', content }
    setMessages(ms => [...ms, optimistic])
    try {
      let id = sid
      if (!id) { id = (await api.createSession(course.id)).id; setSid(id); onSessionCreated(id) }
      const reply = await api.send(id, content, hint)
      setMessages(ms => [...ms, reply])
      setText(''); setCheckMode(false)
      onSent()
    } catch (e) {
      setMessages(ms => ms.filter(m => m !== optimistic))
      setError(e.message)
    } finally { setPending(false) }
  }

  function submit(e) {
    e.preventDefault()
    send(checkMode ? `Çözümümü kontrol eder misin?\n\n${text}` : text)
  }

  return (
    <div className="flex-1 flex flex-col min-h-0">
      <PageHeader title={course.name} subtitle={`Yerel model · Sokratik mod · ${course.instructor_name}`} />
      <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
        {messages.length === 0 && !pending && (
          <div className="max-w-lg mx-auto text-center text-slate-500 text-sm mt-12">
            <div className="text-3xl mb-2">💡</div>
            <p className="font-medium text-slate-700">Bir soru sorarak başla</p>
            <p className="mt-1">Asistan sana hazır cevap vermez; ders materyallerine dayanan sorular ve kademeli
              ipuçlarıyla çözümü kendin bulmana yardım eder.</p>
          </div>
        )}
        {messages.map(m => <Bubble key={m.id} m={m} />)}
        {pending && (
          <div className="flex gap-3 items-center text-sm text-slate-500">
            <div className="w-8 h-8 rounded-full bg-blue-100 grid place-items-center animate-pulse">🤖</div>
            Asistan düşünüyor… <span className="text-xs text-slate-400">(yerel model birkaç saniye sürebilir)</span>
          </div>
        )}
        <div ref={endRef} />
      </div>
      <div className="border-t border-slate-200 bg-white px-6 py-3 space-y-2">
        <Alert>{error}</Alert>
        <div className="flex gap-2">
          <Button variant="ghost" className="!py-1 text-xs" disabled={pending || messages.length === 0}
            onClick={() => send('Bir ipucu verir misin?', true)}>💡 İpucu al</Button>
          <Button variant={checkMode ? 'primary' : 'ghost'} className="!py-1 text-xs" disabled={pending}
            onClick={() => setCheckMode(!checkMode)}>✅ Çözümümü kontrol et</Button>
        </div>
        <form onSubmit={submit} className="flex gap-2 items-end">
          <textarea value={text} onChange={e => setText(e.target.value)} rows={checkMode ? 5 : 2}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(e) } }}
            placeholder={checkMode ? 'Çözümünü buraya yapıştır; asistan hatanın yerini gösterir ama düzeltilmiş cevabı vermez…' : 'Sorunu veya çözümünü yaz… (Enter: gönder, Shift+Enter: yeni satır)'}
            className="flex-1 resize-none px-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm" />
          <Button disabled={pending || !text.trim()} className="!px-4">Gönder</Button>
        </form>
        <p className="text-[11px] text-slate-400 text-center">Nihai çözüm yerine öğrenme desteği sunulur.</p>
      </div>
    </div>
  )
}
