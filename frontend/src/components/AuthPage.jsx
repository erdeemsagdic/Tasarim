import { useState } from 'react'
import { api, auth } from '../api'
import { Alert, Button, Input } from './ui'

export default function AuthPage({ onLogin }) {
  const [mode, setMode] = useState('login')
  const [f, setF] = useState({ email: '', password: '', full_name: '', role: 'student', instructor_code: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setError(''); setBusy(true)
    try {
      if (mode === 'register') await api.register(f)
      const { access_token } = await api.login(f.email, f.password)
      auth.set(access_token)
      onLogin(await api.me())
    } catch (err) {
      setError(err.message)
    } finally { setBusy(false) }
  }

  return (
    <div className="h-full grid place-items-center p-4 bg-gradient-to-br from-slate-50 to-blue-50">
      <form onSubmit={submit} className="w-full max-w-sm bg-white rounded-2xl shadow-sm border border-slate-200 p-6 space-y-4">
        <div className="text-center">
          <div className="text-3xl">🎓</div>
          <h1 className="text-xl font-semibold mt-1">Sokratik AI</h1>
          <p className="text-sm text-slate-500">Ders materyallerine dayalı eğitim asistanı</p>
        </div>
        <div className="grid grid-cols-2 bg-slate-100 rounded-lg p-1 text-sm">
          {['login', 'register'].map(m => (
            <button type="button" key={m} onClick={() => { setMode(m); setError('') }}
              className={`py-1.5 rounded-md cursor-pointer ${mode === m ? 'bg-white shadow-sm font-medium' : 'text-slate-500'}`}>
              {m === 'login' ? 'Giriş yap' : 'Kayıt ol'}
            </button>
          ))}
        </div>
        {mode === 'register' && <Input label="Ad Soyad" value={f.full_name} onChange={set('full_name')} required minLength={2} />}
        <Input label="E-posta" type="email" value={f.email} onChange={set('email')} required autoComplete="username" />
        <Input label="Parola" type="password" value={f.password} onChange={set('password')} required minLength={8}
          autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
        {mode === 'register' && (
          <>
            <div className="text-sm">
              <span className="block mb-1 text-slate-600">Rol</span>
              <div className="flex gap-4">
                {[['student', 'Öğrenci'], ['instructor', 'Öğretim elemanı']].map(([v, l]) => (
                  <label key={v} className="flex items-center gap-1.5">
                    <input type="radio" name="role" value={v} checked={f.role === v} onChange={set('role')} /> {l}
                  </label>
                ))}
              </div>
            </div>
            {f.role === 'instructor' &&
              <Input label="Öğretim elemanı davet kodu" value={f.instructor_code} onChange={set('instructor_code')} required />}
          </>
        )}
        <Alert>{error}</Alert>
        <Button className="w-full" disabled={busy}>{busy ? 'Lütfen bekleyin…' : mode === 'login' ? 'Giriş yap' : 'Hesap oluştur'}</Button>
      </form>
    </div>
  )
}
