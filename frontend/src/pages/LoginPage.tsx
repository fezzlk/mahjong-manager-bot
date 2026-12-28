import { useEffect } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import axios from 'axios'
import { Layers } from 'lucide-react'
import { isAuthenticated } from '@/lib/auth'

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const from = location.state?.from
  const path = typeof from?.pathname === 'string' ? from.pathname + (from.search ?? '') : '/'
  const returnTo = /^\/groups\/[a-f0-9]{24}\/matches\/[a-f0-9]{24}(\?edit_hanchan=[a-f0-9]{24})?$/.test(path) ? path : '/'
  const nextQuery = returnTo === '/' ? '' : `next=${encodeURIComponent(returnTo)}`
  const [searchParams] = useSearchParams()
  const failed = searchParams.has('error')

  // iPhone で LINE アプリを起動するには、LINE の URL そのものをタップしてもらう必要がある。
  // URL の有効期限は1時間なので、開いたままの画面に戻ってきたら取り直す。
  const { data: lineUrl } = useQuery({
    queryKey: ['line-login-url', returnTo],
    queryFn: async () => {
      const res = await axios.get<{ url?: string }>(nextQuery ? `/auth/line/url?${nextQuery}` : '/auth/line/url')
      return res.data.url ?? null
    },
    staleTime: 1000 * 60 * 30,
  })

  useEffect(() => {
    if (isAuthenticated()) {
      navigate(returnTo, { replace: true })
    }
  }, [navigate, returnTo])

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-50 to-indigo-100 px-4">
      <div className="w-full max-w-md">
        <div className="bg-white rounded-2xl shadow-lg p-8">
          <div className="flex flex-col items-center mb-8">
            <div className="w-16 h-16 rounded-2xl bg-primary flex items-center justify-center mb-4">
              <Layers size={32} className="text-white" />
            </div>
            <h1 className="text-2xl font-bold text-foreground">麻雀マネージャー</h1>
            <p className="text-muted-foreground text-sm mt-1">成績・ランキング管理アプリ</p>
          </div>

          {failed && (
            <p role="alert" className="mb-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
              ログインできませんでした。下の「メールアドレスか QR コードでログイン」をお試しください。
            </p>
          )}

          <a
            href={lineUrl ?? (nextQuery ? `/auth/line/login?${nextQuery}` : '/auth/line/login')}
            className="w-full flex items-center justify-center gap-3 px-4 py-3 rounded-lg transition-colors font-medium text-white"
            style={{ backgroundColor: '#06C755' }}
          >
            <LineIcon />
            LINE でログイン
          </a>

          <p className="mt-4 text-center text-sm text-muted-foreground">
            LINE アプリが開かないときは
            <a href={nextQuery ? `/auth/line/login?web=1&${nextQuery}` : "/auth/line/login?web=1"} className="block py-2 text-primary underline">
              メールアドレスか QR コードでログイン
            </a>
          </p>

          <p className="mt-6 text-center text-xs text-muted-foreground">
            ログインすると、LINE と連携してグループの成績データを閲覧・管理できます。
          </p>
          <p className="mt-2 text-center text-xs text-muted-foreground">
            ログインすると、
            <Link to="/terms" className="text-primary underline">利用規約</Link>
            と
            <Link to="/privacy" className="text-primary underline">プライバシーポリシー</Link>
            に同意したものとみなします。
          </p>
        </div>
      </div>
    </div>
  )
}

function LineIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="white" xmlns="http://www.w3.org/2000/svg">
      <path d="M24 10.304c0-5.369-5.383-9.738-12-9.738-6.616 0-12 4.369-12 9.738 0 4.814 4.270 8.846 10.036 9.608.391.084.923.258 1.058.592.121.303.079.778.039 1.084 0 0-.141.846-.171 1.027-.053.303-.242 1.188 1.040.648 1.283-.54 6.922-4.077 9.442-6.980C23.218 13.84 24 12.195 24 10.304z" />
    </svg>
  )
}
