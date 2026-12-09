"use client";

import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { SnapshotPoint } from "@/lib/types";
import { dateText, numberText } from "@/lib/display";

export function GrowthChart({ points }: { points: SnapshotPoint[] }) {
  const sorted = [...points].sort((a, b) => Date.parse(a.captured_at) - Date.parse(b.captured_at));
  if (!sorted.length) return <p className="muted">暂无成长快照</p>;
  return (
    <div className="chart-wrap">
      <div className="chart-key">
        <span>加权互动 WE</span>
        <span>半日流速 / h</span>
      </div>
      <ResponsiveContainer width="100%" height={218}>
        <LineChart data={sorted} margin={{ top: 12, right: 2, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 5" vertical={false} stroke="#dce5df" />
          <XAxis
            dataKey="captured_at"
            tickFormatter={(s) => dateText(s).slice(5)}
            minTickGap={24}
            tick={{ fontSize: 11 }}
            tickLine={false}
          />
          <YAxis yAxisId="we" width={48} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
          <YAxis
            yAxisId="speed"
            orientation="right"
            width={42}
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            content={({ active, payload }) => {
              const p: SnapshotPoint | undefined = payload?.[0]?.payload;
              return active && p ? (
                <div className="chart-tooltip">
                  <b>{dateText(p.captured_at)}</b>
                  <p>加权互动 WE　{numberText(p.weighted_engagement)}</p>
                  <p>半日流速　{numberText(p.velocity_per_hour)} / h</p>
                  <p>12h 增量　{numberText(p.delta_we_12h)}</p>
                  <p>黑马倍数　{numberText(p.outlier_score)}×</p>
                </div>
              ) : null;
            }}
          />
          <Line
            yAxisId="we"
            type="linear"
            dataKey="weighted_engagement"
            name="加权互动 WE"
            stroke="#11725e"
            strokeWidth={2.5}
            dot={{ r: 3 }}
            isAnimationActive={false}
          />
          <Line
            yAxisId="speed"
            type="linear"
            dataKey="velocity_per_hour"
            name="半日流速"
            stroke="#ae691d"
            strokeDasharray="5 3"
            strokeWidth={2}
            dot={{ r: 3 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
