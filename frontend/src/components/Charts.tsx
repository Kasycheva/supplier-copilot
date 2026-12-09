// Графіки на SVG без бібліотек. Правила (skill dataviz): тонкі мітки, заокруглення 4px на кінці,
// 2px проміжок між сегментами, підказка при наведенні, легенда при ≥2 серіях, є вигляд «таблицею»,
// кольори серій — у фіксованому порядку й прив'язані до сутності, а не до місця в рейтингу.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useI18n } from '../i18n'

const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)']

type Tip = { x: number; y: number; content: ReactNode } | null

/** Реальна ширина контейнера: малюємо в пікселях екрана, щоб підписи лишалися 12px, а не розтягувалися. */
function useWidth(fallback = 640) {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(240, Math.round(entry.contentRect.width))))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null
  return (
    <div className="tooltip" style={{ left: `${tip.x}%`, top: `${tip.y}%` }} role="status">
      {tip.content}
    </div>
  )
}

/** Вертикальні стовпчики однієї серії (наприклад, витрати за місяцями). */
export function BarChart({
  items,
  format,
  label,
  highlight,
}: {
  items: { key: string; label: string; value: number }[]
  format: (v: number) => string
  label: string
  highlight?: string
}) {
  const [tip, setTip] = useState<Tip>(null)
  const [ref, W] = useWidth()
  const H = 220
  const top = 24
  const base = H - 24
  const max = Math.max(...items.map((i) => i.value), 1)
  const slot = W / items.length
  const barW = Math.min(56, slot * 0.6)
  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onMouseLeave={() => setTip(null)}>
        <line x1={0} x2={W} y1={base} y2={base} stroke="var(--border-strong)" />
        {items.map((item, i) => {
          const h = ((base - top) * item.value) / max
          const x = slot * i + (slot - barW) / 2
          const y = base - h
          const r = Math.min(4, h / 2)
          return (
            <g key={item.key}>
              <path
                d={`M${x},${base} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${base} Z`}
                fill={item.key === highlight ? 'var(--accent)' : 'var(--accent-soft)'}
              />
              <text x={x + barW / 2} y={y - 6} textAnchor="middle">
                {format(item.value)}
              </text>
              <text x={x + barW / 2} y={H - 6} textAnchor="middle">
                {item.label}
              </text>
              {/* Зона наведення більша за сам стовпчик */}
              <rect
                x={slot * i}
                y={0}
                width={slot}
                height={H}
                fill="transparent"
                onMouseEnter={() =>
                  setTip({ x: ((slot * i + slot / 2) / W) * 100, y: (y / H) * 100, content: `${item.label}: ${format(item.value)}` })
                }
              />
            </g>
          )
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  )
}

/** Горизонтальні смуги з підписами (без окремого графіка — список із величиною). */
export function HBars({ items, format }: { items: { key: string; label: string; value: number; muted?: boolean }[]; format: (v: number) => string }) {
  const max = Math.max(...items.map((i) => i.value), 1)
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {items.map((item) => (
        <div key={item.key} className="hbar">
          <div className="hbar-top">
            <span>{item.label}</span>
            <span className="num" style={{ fontWeight: 600 }}>
              {format(item.value)}
            </span>
          </div>
          <div className="hbar-track" aria-hidden="true">
            <div
              className="hbar-fill"
              style={{ width: `${Math.max(2, (item.value / max) * 100)}%`, background: item.muted ? 'var(--money-bad-soft)' : undefined }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

export type Series = { key: string; label: string; points: { x: string; y: number }[]; dashed?: boolean }

/** Лінії за місяцями (до 3 серій) з перехрестям і підказкою. */
export function LineChart({ series, xs, xLabel, format, label }: {
  series: Series[]
  xs: string[]
  xLabel: (x: string) => string
  format: (v: number) => string
  label: string
}) {
  const [hover, setHover] = useState<number | null>(null)
  const [ref, W] = useWidth()
  const H = 260
  const left = 56
  const right = 16
  const top = 16
  const base = H - 28
  const values = series.flatMap((s) => s.points.map((p) => p.y))
  const lo = Math.min(...values)
  const hi = Math.max(...values)
  const pad = (hi - lo || hi || 1) * 0.15
  const yMin = Math.max(0, lo - pad)
  const yMax = hi + pad
  const xPos = (i: number) => left + (xs.length === 1 ? (W - left - right) / 2 : ((W - left - right) * i) / (xs.length - 1))
  const yPos = (v: number) => base - ((base - top) * (v - yMin)) / (yMax - yMin)
  const ticks = [yMin, (yMin + yMax) / 2, yMax]
  const colorOf = (i: number) => SERIES[i % SERIES.length]
  return (
    <div className="chart" ref={ref}>
      {series.length > 1 && (
        <div className="legend" style={{ marginBottom: 8 }}>
          {series.map((s, i) => (
            <span key={s.key}>
              <i style={{ background: colorOf(i) }} /> {s.label}
            </span>
          ))}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={left} x2={W - right} y1={yPos(v)} y2={yPos(v)} stroke="var(--border)" />
            <text x={left - 8} y={yPos(v) + 4} textAnchor="end">
              {format(v)}
            </text>
          </g>
        ))}
        {xs.map((x, i) => (
          <text key={x} x={xPos(i)} y={H - 8} textAnchor="middle">
            {xLabel(x)}
          </text>
        ))}
        {hover !== null && <line x1={xPos(hover)} x2={xPos(hover)} y1={top} y2={base} stroke="var(--border-strong)" />}
        {series.map((s, si) => {
          const pts = s.points.map((p) => ({ i: xs.indexOf(p.x), y: p.y })).filter((p) => p.i >= 0)
          const d = pts.map((p, k) => `${k ? 'L' : 'M'}${xPos(p.i)},${yPos(p.y)}`).join(' ')
          return (
            <g key={s.key}>
              <path d={d} fill="none" stroke={colorOf(si)} strokeWidth={2} strokeDasharray={s.dashed ? '6 4' : undefined} />
              {pts.map((p) => (
                <circle key={p.i} cx={xPos(p.i)} cy={yPos(p.y)} r={4} fill={colorOf(si)} stroke="var(--surface)" strokeWidth={2} />
              ))}
            </g>
          )
        })}
        {xs.map((x, i) => (
          <rect key={x} x={xPos(i) - (W - left) / xs.length / 2} y={0} width={(W - left) / xs.length} height={H} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
      </svg>
      {hover !== null && (
        <Tooltip
          tip={{
            x: (xPos(hover) / W) * 100,
            y: 10,
            content: (
              <>
                <strong>{xLabel(xs[hover])}</strong>
                {series.map((s) => {
                  const p = s.points.find((pt) => pt.x === xs[hover])
                  return p ? <div key={s.key}>{s.label}: {format(p.y)}</div> : null
                })}
              </>
            ),
          }}
        />
      )}
    </div>
  )
}

/** Стовпчики за місяцями з розбивкою на частини (до 3 частин + «Інше»), легенда і вигляд таблицею. */
export function StackedBars({ months, parts, rows, monthLabel, format, label }: {
  months: string[]
  parts: string[]
  rows: { month: string; name: string; value: number }[]
  monthLabel: (m: string) => string
  format: (v: number) => string
  label: string
}) {
  const { t } = useI18n()
  const [asTable, setAsTable] = useState(false)
  const [tip, setTip] = useState<Tip>(null)
  const colors = [...SERIES, '#94a3b8']
  const value = (m: string, p: string) => rows.filter((r) => r.month === m && r.name === p).reduce((s, r) => s + r.value, 0)
  const totals = months.map((m) => parts.reduce((s, p) => s + value(m, p), 0))
  const max = Math.max(...totals, 1)
  const [ref, W] = useWidth()
  const H = 240
  const base = H - 24
  const top = 16
  const slot = W / months.length
  const barW = Math.min(56, slot * 0.6)
  return (
    <div className="chart" ref={ref} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
        <div className="legend">
          {parts.map((p, i) => (
            <span key={p}>
              <i style={{ background: colors[i] }} /> {p}
            </span>
          ))}
        </div>
        <button type="button" className="linklike" onClick={() => setAsTable((v) => !v)}>
          {asTable ? t('common.showChart') : t('common.showTable')}
        </button>
      </div>
      {asTable ? (
        <div className="table-wrap">
          <table className="t">
            <thead>
              <tr>
                <th scope="col">{t('common.month')}</th>
                {parts.map((p) => (
                  <th key={p} scope="col" className="r">{p}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {months.map((m) => (
                <tr key={m}>
                  <th scope="row">{monthLabel(m)}</th>
                  {parts.map((p) => (
                    <td key={p} className="r num">{format(value(m, p))}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ position: 'relative' }}>
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onMouseLeave={() => setTip(null)}>
            <line x1={0} x2={W} y1={base} y2={base} stroke="var(--border-strong)" />
            {months.map((m, mi) => {
              const x = slot * mi + (slot - barW) / 2
              let y = base
              return (
                <g key={m}>
                  {parts.map((p, pi) => {
                    const h = ((base - top) * value(m, p)) / max
                    y -= h
                    const segY = y
                    return (
                      <rect
                        key={p}
                        x={x}
                        y={segY + 1}
                        width={barW}
                        height={Math.max(0, h - 2)}
                        rx={pi === parts.length - 1 ? 4 : 0}
                        fill={colors[pi]}
                        onMouseEnter={() =>
                          setTip({ x: ((x + barW / 2) / W) * 100, y: (segY / H) * 100, content: `${monthLabel(m)} · ${p}: ${format(value(m, p))}` })
                        }
                      />
                    )
                  })}
                  <text x={x + barW / 2} y={H - 6} textAnchor="middle">
                    {monthLabel(m)}
                  </text>
                </g>
              )
            })}
          </svg>
          <Tooltip tip={tip} />
        </div>
      )}
    </div>
  )
}
