"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export type Candle = { timestamp: string; close: string | number };

export function MarketChart({ candles }: { candles: Candle[] }) {
  const data = candles.map((candle) => ({
    date: new Date(candle.timestamp).toLocaleDateString("en-IN", { day: "2-digit", month: "short" }),
    close: Number(candle.close),
  }));
  if (!data.length) {
    return <div className="chart-empty">Chart data is unavailable from the configured provider.</div>;
  }
  const positive = data[data.length - 1].close >= data[0].close;
  const color = positive ? "#13b887" : "#ef6a78";
  return (
    <div className="chart-wrap" aria-label="Daily closing prices">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <defs>
            <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.22} />
              <stop offset="95%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#202c3d" strokeDasharray="3 5" vertical={false} />
          <XAxis dataKey="date" tick={{ fill: "#728198", fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={26} />
          <YAxis domain={["dataMin - 30", "dataMax + 30"]} tick={{ fill: "#728198", fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(value: number) => `₹${value.toLocaleString("en-IN")}`} />
          <Tooltip
            contentStyle={{ background: "#101a28", border: "1px solid #28364a", borderRadius: 10, color: "#e8eef7" }}
            formatter={(value) => [`₹${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`, "Close"]}
          />
          <Area type="monotone" dataKey="close" stroke={color} strokeWidth={2} fill="url(#priceFill)" activeDot={{ r: 4, fill: color, stroke: "#0a111b", strokeWidth: 2 }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
