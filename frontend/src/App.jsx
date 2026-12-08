import { useCallback, useEffect, useState } from 'react'
import { api, auth } from './api'
import AuthPage from './components/AuthPage'
import Sidebar from './components/Sidebar'
import ChatView from './components/ChatView'
import MaterialsView from './components/MaterialsView'
import CourseSettings from './components/CourseSettings'
import { Empty } from './components/ui'

export default function App() {
  const [user, setUser] = useState(null)
  const [booting, setBooting] = useState(!!auth.token)
  const [courses, setCourses] = useState([])
  const [courseId, setCourseId] = useState(null)
  const [sessions, setSessions] = useState([])
  const [view, setView] = useState({ name: 'chat', sessionId: null })

  const course = courses.find(c => c.id === courseId) || null

  const logout = useCallback(() => {
    auth.clear(); setUser(null); setCourses([]); setCourseId(null); setSessions([])
    setView({ name: 'chat', sessionId: null })
  }, [])

  useEffect(() => {
    window.addEventListener('sa-logout', logout)
    if (auth.token) api.me().then(setUser).catch(() => auth.clear()).finally(() => setBooting(false))
    return () => window.removeEventListener('sa-logout', logout)
  }, [logout])

  const loadCourses = useCallback(async (selectId) => {
    const list = await api.courses()
    setCourses(list)
    setCourseId(prev => selectId ?? (list.some(c => c.id === prev) ? prev : list[0]?.id ?? null))
  }, [])

  useEffect(() => { if (user) loadCourses() }, [user, loadCourses])

  const loadSessions = useCallback(async () => {
    if (!courseId) { setSessions([]); return }
    setSessions(await api.sessions(courseId))
  }, [courseId])

  useEffect(() => { loadSessions() }, [loadSessions])

  function selectCourse(id) { setCourseId(id); setView({ name: 'chat', sessionId: null }) }

  if (booting) return <div className="h-full grid place-items-center text-slate-500">Yükleniyor…</div>
  if (!user) return <AuthPage onLogin={setUser} />

  async function newSession() {
    const s = await api.createSession(courseId)
    await loadSessions()
    setView({ name: 'chat', sessionId: s.id })
  }

  async function removeSession(id) {
    await api.deleteSession(id)
    await loadSessions()
    if (view.sessionId === id) setView({ name: 'chat', sessionId: null })
  }

  return (
    <div className="h-full flex text-slate-800">
      <Sidebar
        user={user} courses={courses} courseId={courseId} onSelectCourse={selectCourse}
        sessions={sessions} view={view} onView={setView} onNewSession={newSession}
        onDeleteSession={removeSession} onCoursesChanged={loadCourses} onLogout={logout}
      />
      <main className="flex-1 min-w-0 flex flex-col">
        {!course ? (
          <Empty title="Henüz bir dersin yok"
            text={user.role === 'instructor'
              ? 'Sol menüden yeni bir ders oluştur ve öğrencilerinle katılım kodunu paylaş.'
              : 'Öğretim elemanından aldığın katılım koduyla bir derse katıl.'} />
        ) : view.name === 'materials' ? (
          <MaterialsView course={course} user={user} />
        ) : view.name === 'settings' && course.is_instructor ? (
          <CourseSettings course={course} onSaved={() => loadCourses(course.id)} />
        ) : (
          <ChatView key={course.id} course={course} sessionId={view.sessionId}
            onSessionCreated={(id) => setView({ name: 'chat', sessionId: id })} onSent={loadSessions} />
        )}
      </main>
    </div>
  )
}
