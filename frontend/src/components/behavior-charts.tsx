"use client";

import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export type RatioPoint = { label: string; ratio: number; color: string; detail: string };
export type HourPoint = { hour: string; share: number; alert: boolean };

/** How far each alerted transaction sits above what this customer normally spends on that channel. */
export function RatioChart({ data }: { data: RatioPoint[] }) {
  return (
    <div className="w-full" style={{ height: data.length * 34 + 16 }} role="img" aria-label={`Bar chart: ${data.length} alerted payments as multiples of the customer's usual amount`}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 52, bottom: 4, left: 0 }}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="label" width={96} tick={{ fontSize: 12, fill: "#526575" }} tickLine={false} axisLine={false} interval={0} />
          <Tooltip cursor={{ fill: "#eaf0f2" }} formatter={(v, _n, item) => [`${Number(v).toFixed(1)}× usual (${(item.payload as RatioPoint).detail})`, "Amount"]} />
          <Bar dataKey="ratio" radius={[0, 4, 4, 0]} maxBarSize={18} minPointSize={2} isAnimationActive={false}>
            {data.map((d, i) => <Cell key={i} fill={d.color} />)}
            <LabelList dataKey="ratio" position="right" formatter={(v) => `${v}×`} style={{ fontSize: 12, fill: "#0f2233", fontWeight: 500 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** When the customer is normally active, with the hours of the alerted transactions highlighted. */
export function HoursChart({ data }: { data: HourPoint[] }) {
  return (
    <div className="h-52 w-full" role="img" aria-label="Bar chart of the customer's usual activity by hour of day; alerted hours are highlighted">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="hour" tick={{ fontSize: 12, fill: "#526575" }} tickLine={false} axisLine={{ stroke: "#c3d0d7" }} interval={2} />
          <YAxis tick={{ fontSize: 12, fill: "#526575" }} tickLine={false} axisLine={false} tickFormatter={(v) => `${v}%`} width={40} />
          <Tooltip formatter={(v) => [`${v}% of their transactions`, "Usual activity"]} />
          <Bar dataKey="share" radius={[4, 4, 0, 0]} maxBarSize={20} isAnimationActive={false}>{data.map((d, i) => <Cell key={i} fill={d.alert ? "#dc2626" : "#5fc4b8"} />)}</Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
