import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-background px-4 text-center">
      <title>ページが見つかりません｜麻雀マネージャー</title>
      <h1 className="text-xl font-bold mb-2">ページが見つかりません</h1>
      <p className="text-sm text-muted-foreground mb-6">
        URL をもう一度お確かめください。
      </p>
      <Link to="/" className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium">
        トップへ戻る
      </Link>
    </div>
  )
}
