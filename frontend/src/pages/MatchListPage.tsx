import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { CalendarDays, ChevronRight, Loader2 } from 'lucide-react'
import api from '@/lib/api'
import type { Match } from '@/types'

export function MatchListPage() {
  const { id } = useParams<{ id: string }>()
  return id ? <MatchPages key={id} groupId={id} /> : null
}

function MatchPages({ groupId }: { groupId: string }) {
  const [paging, setPaging] = useState<{ cursors: (string | undefined)[]; index: number }>({
    cursors: [undefined], index: 0,
  })
  const cursor = paging.cursors[paging.index]
  const { data, isLoading, isFetching, isError, refetch } = useQuery({
    queryKey: ['groups', groupId, 'matches', 'page', cursor],
    queryFn: ({ signal }) => api.get<Match[]>(`/groups/${groupId}/matches`, {
      params: { limit: 20, cursor }, signal,
    }).then((r) => ({
      matches: r.data,
      nextCursor: typeof r.headers['x-next-cursor'] === 'string' ? r.headers['x-next-cursor'] : undefined,
    })),
  })
  const matches = data?.matches

  return (
    <div className="px-4 py-6 max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-6 flex items-center gap-2">
        <CalendarDays size={24} />
        対局履歴
      </h1>

      {isLoading && (
        <div className="flex justify-center py-12">
          <Loader2 className="animate-spin text-muted-foreground" size={24} />
        </div>
      )}
      {isError && (
        <div role="alert" className="mb-4 text-sm">
          <p>対局履歴を読み込めませんでした。</p>
          <button onClick={() => refetch()} className="mt-2 text-primary">再試行</button>
        </div>
      )}

      <div className="space-y-3">
        {matches?.map((match) => (
          <Link
            key={match.id}
            to={`/groups/${groupId}/matches/${match.id}`}
            className="flex items-center justify-between p-4 bg-white rounded-xl border border-border hover:border-primary/50 hover:shadow-sm transition-all"
          >
            <div>
              <p className="font-medium">{formatDate(match.date)}</p>
              <p className="text-sm text-muted-foreground">{match.hanchan_count}半荘</p>
            </div>
            <ChevronRight size={18} className="text-muted-foreground" />
          </Link>
        ))}
      </div>

      {matches?.length === 0 && !isLoading && !isError && (
        <div className="text-center py-12 text-muted-foreground">
          <p>対局履歴がありません。</p>
        </div>
      )}

      <nav aria-label="対局履歴のページ送り" className="mt-6 flex items-center justify-between gap-3">
        <button
          disabled={paging.index === 0 || isFetching}
          onClick={() => setPaging({ ...paging, index: paging.index - 1 })}
          className="rounded-lg border border-border px-4 py-2 text-sm disabled:opacity-40"
        >前へ</button>
        <span aria-live="polite" className="text-sm text-muted-foreground">{paging.index + 1}ページ</span>
        <button
          disabled={!data?.nextCursor || isFetching || isError}
          onClick={() => setPaging({
            cursors: [...paging.cursors.slice(0, paging.index + 1), data?.nextCursor],
            index: paging.index + 1,
          })}
          className="rounded-lg border border-border px-4 py-2 text-sm disabled:opacity-40"
        >次へ</button>
      </nav>
    </div>
  )
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr)
  return d.toLocaleDateString('ja-JP', {
    timeZone: 'Asia/Tokyo',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  })
}
