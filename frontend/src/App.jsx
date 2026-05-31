import { useEffect, useState } from 'react'
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

// 단일 사용자 MVP 대시보드 — FastAPI(/api)에서 수요예측 + VoC 요약을 읽어
// recharts 라인차트(예측) + 스택 바차트(측면별 감성)로 시각화.

// nonce를 바꾸면 재요청(예측 재생성 완료 시 전 패널 새로고침에 사용).
function useApi(path, nonce = 0) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    let alive = true
    setData(null)
    setError(null)
    fetch(path)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [path, nonce])
  return { data, error }
}

// 예측 재생성 트리거: POST 후 상태를 폴링, 완료되면 onDone()으로 패널 새로고침.
function RefreshButton({ onDone }) {
  const [state, setState] = useState('idle')

  async function start() {
    setState('running')
    try {
      await fetch('/api/forecast/refresh', { method: 'POST' })
    } catch {
      setState('error')
      return
    }
    const timer = setInterval(async () => {
      try {
        const s = await (await fetch('/api/forecast/refresh/status')).json()
        if (s.state === 'done') {
          clearInterval(timer)
          setState('done')
          onDone()
          setTimeout(() => setState('idle'), 2500)
        } else if (s.state === 'error') {
          clearInterval(timer)
          setState('error')
        }
      } catch {
        clearInterval(timer)
        setState('error')
      }
    }, 2000)
  }

  const label = {
    idle: '↻ 예측 재생성',
    running: '재생성 중…',
    done: '✓ 완료',
    error: '✗ 실패 (재시도)',
  }[state]

  return (
    <button
      onClick={start}
      disabled={state === 'running'}
      className={`text-sm px-3 py-1.5 rounded-md border transition
        ${state === 'running' ? 'bg-gray-100 text-gray-400 border-gray-200 cursor-wait'
          : state === 'error' ? 'border-rose-300 text-rose-600 hover:bg-rose-50'
          : 'border-indigo-300 text-indigo-600 hover:bg-indigo-50'}`}
    >
      {label}
    </button>
  )
}

function ForecastPanel({ nonce }) {
  const { data, error } = useApi('/api/forecast', nonce)
  if (error) return <Card title="수요예측">에러: {error}</Card>
  if (!data) return <Card title="수요예측">불러오는 중…</Card>
  if (!data.available) return <Card title="수요예측">{data.hint || '데이터 없음'}</Card>

  // 천 USD → 백만 USD($M)로 환산해 가독성↑. lower/upper 있으면 conformal 구간 밴드.
  const hasBand = data.points.some((p) => p.lower_kusd != null)
  const chart = data.points.map((p) => ({
    period: p.period,
    mil: +(p.forecast_kusd / 1000).toFixed(1),
    lo: p.lower_kusd != null ? +(p.lower_kusd / 1000).toFixed(1) : null,
    band: p.lower_kusd != null ? +((p.upper_kusd - p.lower_kusd) / 1000).toFixed(1) : null,
    hi: p.upper_kusd != null ? +(p.upper_kusd / 1000).toFixed(1) : null,
  }))
  const gen = data.generated_at ? data.generated_at.replace('T', ' ') : null
  return (
    <Card title={`수요예측 — 라면 월별 수출 ($M)`}>
      {gen && <p className="text-xs text-gray-400 mb-2">최종 생성: {gen} (cron 매일 자동){hasBand && ` · 밴드 = ${data.interval || '예측구간'}`}</p>}
      <ResponsiveContainer width="100%" height={240}>
        <ComposedChart data={chart} margin={{ top: 5, right: 10, left: -10, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eee" />
          <XAxis dataKey="period" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 11 }} domain={['auto', 'auto']} />
          <Tooltip formatter={(v, name) => [`${v}M$`, name]} />
          {/* 밴드: 하한(투명) 위에 (상한-하한)을 쌓아 음영 영역으로 표시 */}
          {hasBand && <Area dataKey="lo" stackId="band" stroke="none" fill="transparent" isAnimationActive={false} name="하한" legendType="none" />}
          {hasBand && <Area dataKey="band" stackId="band" stroke="none" fill="#c7d2fe" fillOpacity={0.6} isAnimationActive={false} name="80% 구간" />}
          <Line type="monotone" dataKey="mil" stroke="#6366f1" strokeWidth={2} dot={{ r: 3 }} name="수출예측($M)" />
        </ComposedChart>
      </ResponsiveContainer>
    </Card>
  )
}

function VocPanel({ nonce }) {
  const { data, error } = useApi('/api/voc/summary', nonce)
  if (error) return <Card title="VoC 감성">에러: {error}</Card>
  if (!data) return <Card title="VoC 감성">불러오는 중…</Card>
  const m = data.metrics || {}
  // 가로 스택 바: 측면별 긍정/중립/부정 누적
  const height = Math.max(200, data.aspects.length * 34)
  return (
    <Card title={`VoC 측면별 감성 (${data.engine}, 리뷰 ${data.n_reviews}건)`}>
      <p className="text-xs text-gray-500 mb-2">
        aspect F1 {m.aspect_f1} · 감성정확도 {m.sentiment_accuracy}
      </p>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data.aspects} layout="vertical" margin={{ top: 0, right: 10, left: 10, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eee" horizontal={false} />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
          <YAxis type="category" dataKey="aspect" width={56} tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="pos" stackId="s" fill="#10b981" name="긍정" />
          <Bar dataKey="neutral" stackId="s" fill="#d1d5db" name="중립" />
          <Bar dataKey="neg" stackId="s" fill="#f43f5e" name="부정" />
        </BarChart>
      </ResponsiveContainer>
    </Card>
  )
}

function Delta({ value }) {
  if (value === null || value === undefined) return <span className="text-gray-300">—</span>
  const up = value > 0
  return (
    <span className={up ? 'text-emerald-600' : value < 0 ? 'text-rose-600' : 'text-gray-500'}>
      {value > 0 ? '+' : ''}{value.toFixed(2)}%p {up ? '개선' : value < 0 ? '' : ''}
    </span>
  )
}

function BacktestPanel({ nonce }) {
  const { data, error } = useApi('/api/backtest', nonce)
  if (error) return <Card title="백테스트 ablation">에러: {error}</Card>
  if (!data) return <Card title="백테스트 ablation">불러오는 중…</Card>
  if (!data.available) return <Card title="백테스트 ablation">{data.hint || '데이터 없음'}</Card>

  const noexogMase = data.metrics?.['no-exog']?.mase
  const Row = ({ label, mape, mase, winrate, marginal, muted, strong }) => (
    <tr className={`border-t ${muted ? 'text-gray-500' : ''}`}>
      <td className={`py-1.5 pr-4 ${strong ? 'font-semibold' : ''}`}>{label}</td>
      <td className="py-1.5 pr-4 text-right tabular-nums">{mape != null ? `${mape.toFixed(2)}%` : '—'}</td>
      <td className="py-1.5 pr-4 text-right tabular-nums text-gray-500">{mase != null ? mase.toFixed(2) : '—'}</td>
      <td className="py-1.5 pr-4 text-right tabular-nums text-gray-400">{winrate || '—'}</td>
      <td className="py-1.5 text-right tabular-nums"><Delta value={marginal} /></td>
    </tr>
  )

  // per-horizon: h=1..H 의 MAPE 열화 곡선(no-exog vs 검색 vs 전체)
  const hz = data.horizon_mape
  const hzChart = (hz?.noexog || []).map((_, i) => ({
    h: i + 1, noexog: hz.noexog[i], search: hz.search[i], full: hz.full[i],
  }))
  const sig = data.search_significance
  const sigClear = sig && sig.ci90 && sig.ci90[0] > 0   // CI가 0 제외 → 유의

  return (
    <Card title={`롤링 백테스트 ablation — 라면 수출 (${data.n_months}개월, ${data.n_folds}폴드·refit ${data.step}개월 · ${data.horizon}개월 horizon)`}>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-gray-400 text-xs">
            <th className="pb-1 font-normal">구성 (누적 exog)</th>
            <th className="pb-1 font-normal text-right">MAPE</th>
            <th className="pb-1 font-normal text-right">MASE</th>
            <th className="pb-1 font-normal text-right">승률</th>
            <th className="pb-1 font-normal text-right">한계효과</th>
          </tr>
        </thead>
        <tbody>
          <Row label="naive (계절)" mape={data.naive_mape} muted />
          {data.sarima_mape != null && (
            <Row label="SARIMA (통계, exog 없음)" mape={data.sarima_mape}
                 mase={data.metrics?.SARIMA?.mase} muted />
          )}
          {data.sarimax_mape != null && (
            <Row label="⭐ SARIMAX (통계+검색 exog)" mape={data.sarimax_mape}
                 mase={data.metrics?.SARIMAX?.mase} strong />
          )}
          <Row label="no-exog (자기회귀, LightGBM)" mape={data.noexog_mape} mase={noexogMase} />
          {data.steps.map((s) => (
            <Row key={s.label} label={s.label} mape={s.mape} mase={s.mase}
                 winrate={s.winrate} marginal={s.marginal} />
          ))}
          <Row label={`→ 총 순효과 / oracle 상한 ${data.oracle_mape?.toFixed(2)}%`}
               mape={null} marginal={data.total_net} strong />
        </tbody>
      </table>
      <p className="mt-1 text-xs text-gray-400">
        MASE = 계절 naive 대비 스케일정규화 오차(낮을수록 우수, 12-스텝이라 절대값&gt;1 정상) · 승률 = 폴드 중 no-exog 대비 개선 비율
      </p>
      {data.deployed_model && (
        <p className="mt-1 text-xs text-indigo-600">
          📦 배포 예측 모델 = <b>{data.deployed_model}</b> ({data.deployed_mape}% MAPE) — 백테스트 최우수 모델을 forecast에 사용
        </p>
      )}

      {sig && (
        <p className="mt-2 text-xs">
          <span className="text-gray-500">검색 한계효과 유의성:</span>{' '}
          평균 <b>{sig.mean > 0 ? '+' : ''}{sig.mean}%p</b> · 승률 {sig.winrate} ·
          90% CI [{sig.ci90[0] > 0 ? '+' : ''}{sig.ci90[0]}, {sig.ci90[1] > 0 ? '+' : ''}{sig.ci90[1]}]%p{' '}
          <span className={sigClear ? 'text-emerald-600' : 'text-amber-600'}>
            {sigClear ? '(0 제외 → 유의)' : '(0 포함 → noise 가능)'}
          </span>
        </p>
      )}

      {hzChart.length > 0 && (
        <>
          <p className="mt-4 mb-1 text-xs text-gray-400">per-horizon MAPE — 예측 시계가 길수록 오차 열화</p>
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={hzChart} margin={{ top: 5, right: 10, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#eee" />
              <XAxis dataKey="h" tick={{ fontSize: 11 }} label={{ value: 'h(개월)', position: 'insideBottomRight', fontSize: 10, offset: -2 }} />
              <YAxis tick={{ fontSize: 11 }} unit="%" />
              <Tooltip formatter={(v) => `${(+v).toFixed(1)}%`} labelFormatter={(h) => `h=${h}`} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Line type="monotone" dataKey="noexog" stroke="#94a3b8" strokeWidth={1.5} dot={false} name="no-exog" />
              <Line type="monotone" dataKey="search" stroke="#6366f1" strokeWidth={1.5} dot={false} name="검색" />
              <Line type="monotone" dataKey="full" stroke="#10b981" strokeWidth={1.5} dot={false} name="전체" />
            </LineChart>
          </ResponsiveContainer>
        </>
      )}

      {data.probes?.length > 0 && (
        <>
          <p className="mt-4 mb-1 text-xs text-gray-400">probe (검색 baseline 대비, 순서 무관)</p>
          <table className="w-full text-sm">
            <tbody>
              {data.probes.map((p) => (
                <tr key={p.label} className="border-t">
                  <td className="py-1.5 pr-4">
                    {p.label}
                    {p.note && <span className="ml-2 text-xs text-amber-600">⚠ {p.note}</span>}
                  </td>
                  <td className="py-1.5 pr-4 text-right tabular-nums">{p.mape.toFixed(2)}%</td>
                  <td className="py-1.5 text-right tabular-nums"><Delta value={p.delta_vs_search} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Card>
  )
}

function Card({ title, children }) {
  return (
    <section className="bg-white rounded-xl shadow-sm border border-gray-100 p-5">
      <h2 className="font-semibold mb-3">{title}</h2>
      {children}
    </section>
  )
}

export default function App() {
  const [nonce, setNonce] = useState(0)
  return (
    <div className="min-h-screen bg-gray-50 text-gray-900">
      <header className="border-b bg-white">
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold">🍜 라면 수요 · VoC 인사이트</h1>
            <p className="text-sm text-gray-500">단일 사용자 MVP · React + Vite + Tailwind · FastAPI · recharts</p>
          </div>
          <RefreshButton onDone={() => setNonce((n) => n + 1)} />
        </div>
      </header>
      <main className="max-w-4xl mx-auto px-6 py-6 space-y-6">
        <div className="grid gap-6 md:grid-cols-2">
          <ForecastPanel nonce={nonce} />
          <VocPanel nonce={nonce} />
        </div>
        <BacktestPanel nonce={nonce} />
      </main>
    </div>
  )
}
