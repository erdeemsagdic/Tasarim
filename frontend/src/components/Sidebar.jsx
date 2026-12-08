import { useState } from 'react'
import { api } from '../api'
import { Alert, Button } from './ui'

export default function Sidebar({ user, courses, courseId, onSelectCourse, sessions, view, onView,
  onNewSession, onDeleteSession, onCoursesChanged, onLogout }) {
  const [adding, setAdding] = useState(false)
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const isInstructor = user.role === 'instructor'
  const course = courses.find(c => c.id === courseId)

  async function submit(e) {
    e.preventDefault(); setError('')
    try {
      const c = isInstructor ? await api.createCourse({ name: value }) : await api.joinCourse(value)
      setValue(''); setAdding(false)
      await onCoursesChanged(c.id)
      onView(isInstructor ? { name: 'settings' } : { name: 'chat', sessionId: null })
    } catch (err) { setError(err.message) }
  }

  const item = (active) => `w-full text-left px-3 py-1.5 rounded-md text-sm truncate cursor-pointer ${active ? 'bg-blue-50 text-blue-700 font-medium' : 'hover:bg-slate-100'}`

  return (
    <aside className="w-72 shrink-0 border-r border-slate-200 bg-white flex flex-col">
      <div className="px-4 py-4 font-semibold flex items-center gap-2">🎓 Sokratik AI</div>
      <div className="px-3">
        <Button className="w-full" onClick={onNewSession} disabled={!courseId}>+ Yeni sohbet</Button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        <section>
          <div className="flex items-center justify-between px-1 mb-1">
            <h3 className="text-xs font-semibold text-slate-400 tracking-wide">DERSLER</h3>
            <button className="text-xs text-blue-600 hover:underline cursor-pointer" onClick={() => setAdding(!adding)}>
              {isInstructor ? '+ Ders oluştur' : '+ Derse katıl'}
            </button>
          </div>
          {adding && (
            <form onSubmit={submit} className="space-y-2 mb-2">
              <input autoFocus value={value} onChange={e => setValue(e.target.value)} required
                placeholder={isInstructor ? 'Ders adı' : 'Katılım kodu (ör. K7M2QX)'}
                className="w-full px-2 py-1.5 text-sm rounded-md border border-slate-300" />
              <Alert>{error}</Alert>
              <Button className="w-full !py-1.5">{isInstructor ? 'Oluştur' : 'Katıl'}</Button>
            </form>
          )}
          {courses.map(c => (
            <button key={c.id} className={item(c.id === courseId)} onClick={() => onSelectCourse(c.id)}>{c.name}</button>
          ))}
        </section>

        {course && (
          <section>
            <h3 className="text-xs font-semibold text-slate-400 tracking-wide px-1 mb-1">SOHBETLER</h3>
            {sessions.length === 0 && <p className="text-xs text-slate-400 px-1">Henüz sohbet yok.</p>}
            {sessions.map(s => (
              <div key={s.id} className="group flex items-center">
                <button className={item(view.name === 'chat' && view.sessionId === s.id)}
                  onClick={() => onView({ name: 'chat', sessionId: s.id })}>{s.title}</button>
                <button title="Sohbeti sil" onClick={() => onDeleteSession(s.id)}
                  className="opacity-0 group-hover:opacity-100 text-slate-400 hover:text-red-600 px-1 cursor-pointer">×</button>
              </div>
            ))}
          </section>
        )}
      </nav>

      {course && (
        <div className="px-3 py-2 border-t border-slate-200 space-y-1">
          <button className={item(view.name === 'materials')} onClick={() => onView({ name: 'materials' })}>
            📄 {isInstructor ? 'Ders materyalleri' : 'Materyaller'}
          </button>
          {course.is_instructor && (
            <button className={item(view.name === 'settings')} onClick={() => onView({ name: 'settings' })}>⚙️ Ders ayarları</button>
          )}
        </div>
      )}
      <div className="px-4 py-3 border-t border-slate-200 flex items-center justify-between text-sm">
        <div className="min-w-0">
          <div className="truncate font-medium">{user.full_name}</div>
          <div className="text-xs text-slate-500">{isInstructor ? 'Öğretim elemanı' : 'Öğrenci'}</div>
        </div>
        <button onClick={onLogout} className="text-slate-500 hover:text-slate-800 text-xs cursor-pointer">Çıkış</button>
      </div>
    </aside>
  )
}
