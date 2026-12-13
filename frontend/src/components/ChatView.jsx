import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Alert, Button, PageHeader } from './ui'

const LEVELS = { 1: 'Kavram ve formül', 2: 'Değerleri eşleştirme', 3: 'Adım adım plan', 4: 'Güçlendirilmiş ipucu' }
const INTENTS = {
  concept: 'Kavram sorusu', problem: 'Problem çözme', answer_request: 'Doğrudan cevap talebi',
  solution_check: 'Çözüm kontrolü', off_topic: 'Genel', injection: 'Kural dışı istek',
}

// Modelin kullandığı [K1], [K1, K2] gibi kaynak etiketleri metinden kaldırılır;
// kaynaklar yanıtın altında dosya/sayfa olarak gösterilir.
function stripCitations(text) {
  return text
    .replace(/\s*\[\s*K\d+(\s*[,;]\s*K?\d+)*\s*\]/g, '')
    .replace(/[ \t]+([.,;:!?])/g, '$1')
}

// **kalın** ve `kod` biçimlendirmesi (HTML kullanmadan, güvenli)
function Inline({ text }) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((t, i) => {
    if (t.startsWith('**') && t.endsWith('**') && t.length > 4) return <strong key={i}>{t.slice(2, -2)}</strong>
    if (t.startsWith('`') && t.endsWith('`') && t.length > 2) return <code key={i} className="bg-slate-100 px-1 rounded">{t.slice(1, -1)}</code>
    return t
  })
}

// Formül satırları (ör. "Gecikme = Mesafe / Hız") ayrı ve vurgulu gösterilir
const FORMULA_RX = /^\s*[^=?\n]{1,60}\s=\s[^=?\n]{1,80}$/

function Paragraph({ para }) {
  const lines = para.split('\n')
  return (
    <div className="space-y-1">
      {lines.map((ln, k) => {
        const bullet = ln.match(/^\s*[-*•]\s+(.*)$/)
        if (bullet) return <div key={k} className="flex gap-2"><span>•</span><span><Inline text={bullet[1]} /></span></div>
        if (FORMULA_RX.test(ln) && !/\d{2,}/.test(ln))
          return <div key={k} className="font-mono text-[13px] bg-blue-50 border border-blue-100 rounded px-2 py-1 inline-block"><Inline text={ln.trim()} /></div>
        return <div key={k}><Inline text={ln} /></div>
      })}
    </div>
  )
}

// Basit biçimlendirme: ``` kod blokları ve paragraflar
function MessageBody({ text }) {
  const parts = stripCitations(text).split(/```[^\n]*\n?/)
  return (
    <div className="msg-body text-sm leading-relaxed">
      {parts.map((p, i) => i % 2 === 1
        ? <pre key={i}><code>{p.replace(/\n$/, '')}</code></pre>
        : p.split(/\n{2,}/).filter(Boolean).map((para, j) => (
          <Paragraph key={`${i}-${j}`} para={para} />
        )))}
    </div>
  )
}

const prettyName = (f) => f.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' ').trim()

// Kaynaklar: dosya bazında gruplanmış tek satır; tıklayınca sayfalar ve alıntılar açılır
function WebSources({ items }) {
  if (!items.length) return null
  return (
    <div className="mt-1 text-xs text-slate-500 flex flex-wrap items-center gap-x-2 gap-y-1">
      <span>🌐 <span className="font-medium">Web:</span></span>
      {items.map(w => (
        <a key={w.url} href={w.url} target="_blank" rel="noopener noreferrer"
          className="text-blue-700 hover:underline truncate max-w-[16rem]">{w.title}</a>
      ))}
    </div>
  )
}

function Sources({ sources }) {
  const [open, setOpen] = useState(false)
  const [page, setPage] = useState(null)
  if (!sources?.length) return null
  const web = sources.filter(s => s.kind === 'web' && /^https?:\/\//.test(s.url))
  const pdf = sources.filter(s => s.kind !== 'web')
  if (!pdf.length) return <div className="mt-2 pt-2 border-t border-slate-100"><WebSources items={web} /></div>
  const files = []
  for (const s of pdf) {
    let f = files.find(x => x.name === s.file_name)
    if (!f) files.push(f = { name: s.file_name, pages: [] })
    let pg = f.pages.find(x => x.page === s.page)
    if (!pg) f.pages.push(pg = { page: s.page, excerpts: [] })
    pg.excerpts.push(s.excerpt)
  }
  files.forEach(f => f.pages.sort((a, b) => a.page - b.page))
  const summary = files.map(f => `${prettyName(f.name)} · s. ${f.pages.map(p => p.page).join(', ')}`).join('  |  ')

  return (
    <div className="mt-2 pt-2 border-t border-slate-100">
      <button onClick={() => { setOpen(!open); setPage(null) }}
        className="text-xs text-slate-500 hover:text-blue-700 cursor-pointer flex items-center gap-1.5 text-left">
        <span>📚</span>
        <span className="truncate max-w-[32rem]"><span className="font-medium">Kaynak:</span> {summary}</span>
        <span className="text-slate-400">{open ? '▴' : '▾'}</span>
      </button>
      <WebSources items={web} />
      {open && (
        <div className="mt-2 space-y-2">
          {files.map(f => (
            <div key={f.name} className="text-xs">
              <div className="text-slate-600 font-medium mb-1">{prettyName(f.name)}</div>
              <div className="flex flex-wrap gap-1">
                {f.pages.map(p => {
                  const key = `${f.name}#${p.page}`
                  return (
                    <button key={key} onClick={() => setPage(page === key ? null : key)}
                      className={`px-2 py-0.5 rounded-full border cursor-pointer ${page === key ? 'border-blue-400 bg-blue-50 text-blue-700' : 'border-slate-200 hover:bg-slate-50 text-slate-600'}`}>
                      Sayfa {p.page}
                    </button>
                  )
                })}
              </div>
              {f.pages.filter(p => page === `${f.name}#${p.page}`).map(p => (
                <blockquote key={p.page} className="mt-2 text-slate-600 bg-slate-50 border-l-2 border-blue-300 px-3 py-2 rounded whitespace-pre-wrap">
                  {p.excerpts.join('\n…\n')}…
                </blockquote>
              ))}
            </div>
          ))}
        </div>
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
          <HintMeter level={m.intent === 'concept' ? null : m.hint_level} />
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
  const [modelLabel, setModelLabel] = useState('Model')
  useEffect(() => {
    api.health().then(h => setModelLabel(h.provider === 'gemini' ? `Bulut model (${h.llm_model})` : `Yerel model (${h.llm_model})`))
      .catch(() => {})
  }, [])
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
      <PageHeader title={course.name} subtitle={`${modelLabel} · Sokratik mod · ${course.instructor_name}`} />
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
