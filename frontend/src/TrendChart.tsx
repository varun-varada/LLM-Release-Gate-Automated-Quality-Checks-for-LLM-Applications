import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

type Point = { name: string; recall: number | null; fields: number | null }

export default function TrendChart({ data }: { data: Point[] }) {
  return <ResponsiveContainer width="100%" height="100%">
    <LineChart data={data} margin={{ left: -10, right: 18, top: 12, bottom: 0 }} accessibilityLayer>
      <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="4 4" />
      <XAxis dataKey="name" tick={{ fill: 'var(--muted-text)', fontSize: 12 }} axisLine={false} tickLine={false} tickMargin={10} />
      <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickFormatter={value => `${value}%`} tick={{ fill: 'var(--muted-text)', fontSize: 11 }} axisLine={false} tickLine={false} />
      <Tooltip formatter={value => `${value}%`} contentStyle={{ borderColor: 'var(--border)', background: 'var(--panel)', borderRadius: 10 }} />
      <Line type="linear" name="Sales-lead recall" dataKey="recall" stroke="var(--accent)" strokeWidth={3} dot={{ r: 4 }} activeDot={{ r: 6 }} isAnimationActive={false} />
      <Line type="linear" name="Field accuracy" dataKey="fields" stroke="var(--chart-secondary)" strokeWidth={2} strokeDasharray="5 3" dot={{ r: 3 }} isAnimationActive={false} />
    </LineChart>
  </ResponsiveContainer>
}
