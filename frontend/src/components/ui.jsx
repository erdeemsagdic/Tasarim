export function Button({ variant = 'primary', className = '', ...props }) {
  const styles = {
    primary: 'bg-blue-600 text-white hover:bg-blue-700 disabled:bg-blue-300',
    secondary: 'bg-white text-slate-700 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400',
    ghost: 'text-blue-700 border border-blue-200 hover:bg-blue-50 disabled:text-slate-400',
    danger: 'text-red-600 hover:bg-red-50',
  }
  return <button className={`px-3 py-2 rounded-lg text-sm font-medium transition cursor-pointer disabled:cursor-not-allowed ${styles[variant]} ${className}`} {...props} />
}

export function Input({ label, className = '', ...props }) {
  return (
    <label className="block text-sm">
      {label && <span className="block mb-1 text-slate-600">{label}</span>}
      <input className={`w-full px-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 ${className}`} {...props} />
    </label>
  )
}

export function Textarea({ label, ...props }) {
  return (
    <label className="block text-sm">
      {label && <span className="block mb-1 text-slate-600">{label}</span>}
      <textarea className="w-full px-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500" {...props} />
    </label>
  )
}

export function Alert({ children, kind = 'error' }) {
  if (!children) return null
  const c = kind === 'error' ? 'bg-red-50 text-red-700 border-red-200' : 'bg-green-50 text-green-700 border-green-200'
  return <div className={`text-sm border rounded-lg px-3 py-2 ${c}`}>{children}</div>
}

export function Empty({ title, text, action }) {
  return (
    <div className="flex-1 grid place-items-center p-8">
      <div className="text-center max-w-md">
        <div className="text-4xl mb-3">🎓</div>
        <h2 className="text-lg font-semibold mb-1">{title}</h2>
        <p className="text-slate-500 text-sm mb-4">{text}</p>
        {action}
      </div>
    </div>
  )
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <header className="px-6 py-4 border-b border-slate-200 bg-white flex items-center justify-between gap-4">
      <div>
        <h1 className="font-semibold">{title}</h1>
        {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex gap-2">{children}</div>
    </header>
  )
}
