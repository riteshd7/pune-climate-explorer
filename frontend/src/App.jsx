import { useEffect, useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

export default function App() {
  const [projection, setProjection] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadProjections() {
      try {
        const response = await fetch(`${import.meta.env.VITE_API_BASE_URL || ''}/api/projections/annual`, {
          signal: controller.signal,
        })
        if (!response.ok) {
          throw new Error(`The API returned HTTP ${response.status}.`)
        }
        setProjection(await response.json())
      } catch (err) {
        if (err.name !== 'AbortError') {
          setError(err.message)
        }
      }
    }

    loadProjections()
    return () => controller.abort()
  }, [])

  return (
    <main>
      <h1>Pune Climate Explorer</h1>
      {error && <p role="alert">Could not load projections. {error}</p>}
      {!error && !projection && <p role="status">Loading projections…</p>}

      {projection?.late_period_summary && (
        <section className="summary-card" aria-labelledby="summary-title">
          <h2 id="summary-title">Average projected warming, 2057–2076</h2>
          <p className="summary-value">
            {projection.late_period_summary.mean_change_c >= 0 ? '+' : ''}
            {projection.late_period_summary.mean_change_c.toFixed(2)} °C
          </p>
          <p>
            Relative to {projection.baseline_period}. Average projected
            temperature: {projection.late_period_summary.mean_projected_c.toFixed(2)} °C.
          </p>
        </section>
      )}
      
      {projection && (
        <section aria-labelledby="chart-title">
          <h2 id="chart-title">Projected annual temperature change</h2>
          <p>
            {projection.model} · {projection.scenario.toUpperCase()} ·
            {' '}Relative to {projection.baseline_period}
          </p>

          <ResponsiveContainer width="100%" height={360}>
            <LineChart data={projection.annual_projections}>
              <CartesianGrid stroke="#dbe4e8" vertical={false} />
              <XAxis dataKey="year" minTickGap={28} />
              <YAxis unit=" °C" />
              <Tooltip
                labelFormatter={(year) => `Year ${year}`}
                formatter={(value) => [`${Number(value).toFixed(2)} °C`, 'Change']}
              />
              <Line
                dataKey="change_from_baseline_c"
                stroke="#087f75"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </section>
      )}
    </main>
  )
}