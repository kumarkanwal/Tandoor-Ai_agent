import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
} from "recharts";
import { money, label, type Row } from "./api";
const colors = ["#c2410c", "#fb923c", "#a8a29e", "#78716c", "#fdba74"];
const tick = { fontSize: 11, fill: "var(--muted)" };
const tooltip = {
  background: "var(--surface)",
  border: "1px solid var(--border)",
  borderRadius: 12,
  color: "var(--text)",
};
export function RevenueChart({ data }: { data: Row[] }) {
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={data}
          margin={{ top: 16, right: 16, bottom: 4, left: 0 }}
        >
          <CartesianGrid
            vertical={false}
            stroke="var(--border)"
            strokeDasharray="3 4"
          />
          <XAxis
            dataKey="day"
            tick={tick}
            axisLine={false}
            tickLine={false}
            tickFormatter={(s) =>
              new Date(s + "T12:00:00").toLocaleDateString("en-GB", {
                day: "numeric",
                month: "short",
              })
            }
          />
          <YAxis
            tick={tick}
            axisLine={false}
            tickLine={false}
            width={52}
            tickFormatter={(v) => (v >= 1000 ? v / 1000 + "k" : v)}
          />
          <Tooltip
            contentStyle={tooltip}
            formatter={(v) => [money(v), "Revenue"]}
          />
          <Line
            type="monotone"
            dataKey="revenue"
            stroke="#c2410c"
            strokeWidth={3}
            dot={false}
            activeDot={{ r: 5 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
export function TypeChart({ data }: { data: Row[] }) {
  return (
    <div className="donut-wrap">
      <div className="donut">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="count"
              nameKey="type"
              innerRadius="64%"
              outerRadius="90%"
              paddingAngle={3}
              stroke="none"
            >
              {data.map((d, i) => (
                <Cell key={d.type} fill={colors[i % colors.length]} />
              ))}
            </Pie>
            <Tooltip contentStyle={tooltip} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="legend">
        {data.map((d, i) => (
          <div key={d.type}>
            <span style={{ background: colors[i % colors.length] }} />
            {label(d.type)}
            <b>{d.count}</b>
          </div>
        ))}
      </div>
    </div>
  );
}
export function TopChart({ data }: { data: Row[] }) {
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 18 }}>
          <CartesianGrid
            horizontal={false}
            stroke="var(--border)"
            strokeDasharray="3 4"
          />
          <XAxis type="number" tick={tick} axisLine={false} />
          <YAxis
            type="category"
            dataKey="name"
            tick={tick}
            width={115}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip contentStyle={tooltip} />
          <Bar dataKey="quantity" fill="#c2410c" radius={[0, 5, 5, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
export function Spark({ data }: { data: number[] }) {
  const max = Math.max(...data, 1);
  const min = Math.min(...data, 0);
  const points = data.map((n, i) => [
    (i * 80) / Math.max(1, data.length - 1),
    25 - ((n - min) / (max - min)) * 22,
  ]);
  return (
    <svg className="spark" viewBox="0 0 80 30" aria-hidden="true">
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points.map((p) => p.join(",")).join(" ")}
      />
    </svg>
  );
}
