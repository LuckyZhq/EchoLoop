import { useId } from "react";
import type { Chart } from "./types";

const SERIES_COLORS = ["var(--ll-orange-text)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"];
const seriesColor = (index: number) => SERIES_COLORS[index % SERIES_COLORS.length];

function formatValue(value: number, unit = "") {
  const number = value.toLocaleString("en-US", { maximumFractionDigits: 20 });
  if (unit === "$") return `$${number}`;
  return unit ? `${number}${["%", "k"].includes(unit) ? "" : " "}${unit}` : number;
}

function ChartTable({ chart, title }: { chart: Chart; title: string }) {
  return <div className="writing-chart-scroll" tabIndex={0} role="region" aria-label={title}>
    <table aria-label={title}>
      <thead><tr><th scope="col">类别</th>{chart.series.map(series => <th scope="col" key={series.name}>{series.name}</th>)}</tr></thead>
      <tbody>{chart.categories.map((category, i) => <tr key={category}>
        <th scope="row">{category}</th>
        {chart.series.map(series => <td key={series.name}>{formatValue(series.values[i], chart.unit)}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

function Plot({ chart, titleId }: { chart: Chart; titleId: string }) {
  const width = 580, height = 258, left = 72, right = 15, top = 12, bottom = 36;
  const values = chart.series.flatMap(series => series.values);
  const min = Math.min(0, ...values), max = Math.max(0, ...values);
  const magnitude = 10 ** Math.floor(Math.log10((max - min || 1) / 5));
  const step = ([1, 2, 5, 10].find(factor => factor * magnitude >= (max - min || 1) / 5) ?? 10) * magnitude;
  const low = Math.floor(min / step), high = Math.max(low + 1, Math.ceil(max / step));
  const y = (value: number) => top + (height - top - bottom) * (high - value / step) / (high - low);
  const band = (width - left - right) / chart.categories.length;
  const x = (index: number) => left + band * (index + .5);
  const barWidth = Math.min(25, band * .7 / chart.series.length);
  return <svg className="writing-plot" viewBox={`0 0 ${width} ${height}`} role="img" aria-labelledby={titleId}>
    {Array.from({ length: high - low + 1 }, (_, i) => {
      const tick = low + i;
      const value = Number((tick * step).toPrecision(12));
      return <g key={tick}><line x1={left} x2={width - right} y1={y(value)} y2={y(value)} className={tick === 0 ? "writing-chart-axis" : "writing-chart-grid"} />
        <text x={left - 5} y={y(value)} textAnchor="end" dominantBaseline="middle">{formatValue(value, chart.unit)}</text></g>;
    })}
    {chart.series.map((series, j) => <g key={series.name} style={{ color: seriesColor(j) }}>
      {chart.kind === "line" && <polyline points={series.values.map((value, i) => `${x(i)},${y(value)}`).join(" ")} fill="none" stroke="currentColor" strokeWidth={2} />}
      {series.values.map((value, i) => {
        const title = <title>{series.name} · {chart.categories[i]}: {formatValue(value, chart.unit)}</title>;
        return chart.kind === "line"
          ? <circle key={i} cx={x(i)} cy={y(value)} r={4} fill="currentColor" stroke="var(--ll-paper)" strokeWidth={1}>{title}</circle>
          : <rect key={i} x={x(i) + (j - chart.series.length / 2) * barWidth + 1} y={Math.min(y(0), y(value))}
            width={barWidth - 2} height={Math.abs(y(value) - y(0)) || 1} fill="currentColor">{title}</rect>;
      })}
    </g>)}
    {chart.categories.map((category, i) => <text key={category} x={x(i)} y={height - 16} textAnchor="middle">{category}</text>)}
  </svg>;
}

export function WritingChart({ chart }: { chart: Chart }) {
  const titleId = useId();
  const title = chart.unit ? `${chart.title} (${chart.unit === "k" ? "thousands" : chart.unit})` : chart.title;
  return <figure lang="en" className="writing-chart">
    <figcaption id={titleId}>{title}</figcaption>
    {chart.kind === "table" ? <ChartTable chart={chart} title={title} /> : <>
      <ul className="writing-chart-legend" aria-label="图例" lang="zh-CN">
        {chart.series.map((series, i) => <li key={series.name}><i style={{ background: seriesColor(i) }} /><span lang="en">{series.name}</span></li>)}
      </ul>
      <div className="writing-plot-scroll"><Plot chart={chart} titleId={titleId} /></div>
      <details><summary lang="zh-CN">查看图表数值</summary><ChartTable chart={chart} title={title} /></details>
    </>}
  </figure>;
}
