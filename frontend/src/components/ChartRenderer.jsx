import React, { useState, useRef, useCallback, useMemo } from "react";
import {
  BarChart, Bar, LineChart, Line,
  PieChart, Pie,
  AreaChart, Area,
  ScatterChart, Scatter, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer, LabelList,
} from "recharts";

// matplotlib's actual default color cycle ("tab10")
const palette = [
  "#1f77b4", // blue
  "#ff7f0e", // orange
  "#2ca02c", // green
  "#d62728", // red
  "#9467bd", // purple
  "#8c564b", // brown
  "#e377c2", // pink
  "#7f7f7f", // gray
  "#bcbd22", // olive
  "#17becf", // cyan
];

// matplotlib's default font stack
const MPL_FONT = '"DejaVu Sans", "Bitstream Vera Sans", Arial, sans-serif';

const MAX_CATEGORIES = 14; // beyond this, aggregate the tail into "Other"

/**
 * Parse a possibly-formatted numeric string defensively:
 * '26,850' -> 26850, '$1,200.50' -> 1200.5, '26.85T' -> 26850000000000,
 * '600M' -> 600000000, '12%' -> 12. Returns 0 if not parseable.
 * This is a second line of defense — the backend should already normalize
 * these, but a table spanning trillions to millions in mixed abbreviated
 * units is exactly the kind of data that silently becomes 0 if any single
 * layer misses a format, so we parse defensively here too.
 */
const UNIT_MULT = { k: 1e3, m: 1e6, b: 1e9, t: 1e12 };
function parseNumeric(value) {
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (value == null) return 0;
  const str = String(value).trim();
  const match = str.match(/^\$?-?([\d,]+\.?\d*)\s*([kmbtKMBT])?%?$/);
  if (!match) {
    const fallback = Number(str);
    return Number.isFinite(fallback) ? fallback : 0;
  }
  let num = parseFloat(match[1].replace(/,/g, ""));
  if (!Number.isFinite(num)) return 0;
  const unit = match[2];
  if (unit) num *= UNIT_MULT[unit.toLowerCase()];
  return num;
}

// Format large numbers the way a matplotlib axis formatter typically would:
// plain with thousands separators, or abbreviated for very large magnitudes.
function formatAxisNumber(value) {
  const abs = Math.abs(value);
  if (abs >= 1e12) return (value / 1e12).toFixed(abs % 1e12 === 0 ? 0 : 1) + "T";
  if (abs >= 1e9) return (value / 1e9).toFixed(abs % 1e9 === 0 ? 0 : 1) + "B";
  if (abs >= 1e6) return (value / 1e6).toFixed(abs % 1e6 === 0 ? 0 : 1) + "M";
  if (abs >= 1e3) return value.toLocaleString();
  return String(value);
}

/**
 * Reduce a long category list to the top N by value plus a single
 * aggregated "Other (n)" bucket — the same thing a careful analyst does
 * before handing a 200-row table to matplotlib, since an unlabeled wall of
 * bars communicates nothing.
 */
function limitCategories(rows, xKey, yKey) {
  if (rows.length <= MAX_CATEGORIES) return rows;
  const sorted = [...rows].sort((a, b) => parseNumeric(b[yKey]) - parseNumeric(a[yKey]));
  const head = sorted.slice(0, MAX_CATEGORIES - 1);
  const tail = sorted.slice(MAX_CATEGORIES - 1);
  const otherTotal = tail.reduce((sum, r) => sum + parseNumeric(r[yKey]), 0);
  return [
    ...head,
    { [xKey]: `Other (${tail.length})`, [yKey]: otherTotal },
  ];
}

/**
 * Resolve a field's value from a row even if the row's actual key differs
 * from the configured field name by case or surrounding whitespace. A chart
 * config's x/y names come from one LLM call, the row data from a separate
 * table-extraction step — a mismatch between them (e.g. 'Country' vs
 * 'country ') means every row silently reads as undefined, every value
 * parses to 0, and the chart collapses to nothing. Falling back to a
 * case-insensitive, trimmed match catches that instead of failing silently.
 */
function resolveFieldValue(row, field) {
  if (row == null || field == null) return undefined;
  if (Object.prototype.hasOwnProperty.call(row, field)) return row[field];
  const target = String(field).trim().toLowerCase();
  const matchKey = Object.keys(row).find((k) => k.trim().toLowerCase() === target);
  return matchKey !== undefined ? row[matchKey] : undefined;
}

/**
 * Props
 *  - data:  array of objects (the rows returned from the backend)
 *  - config: { type, x, y, series?, title? }
 *
 * Supports the five chart types listed in the backend schema.
 * Visual language is a faithful match to matplotlib's own default look:
 * white plot background, DejaVu Sans, tab10 color cycle, solid black axis
 * spines, outward ticks, and bar-label value annotations.
 */
export default function ChartRenderer({ data, config }) {
  const [hiddenKeys, setHiddenKeys] = useState(new Set());
  const chartRef = useRef(null);

  const toggleKey = useCallback((key) => {
    setHiddenKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  const handleLegendClick = useCallback((e) => {
    if (e && e.dataKey) toggleKey(e.dataKey);
  }, [toggleKey]);

  const { type, title, x, y, options = {} } = config || {};
  const yFields = Array.isArray(y) ? y : [y];

  // Coerce every y-field to a real number up front, and normalize the x
  // field onto its exact configured key too — this is what actually fixes
  // both bars silently rendering at zero height (e.g. '26.85T') and charts
  // going fully blank when the row's key doesn't exactly match config.x/y.
  const numericData = useMemo(() => {
    if (!data) return [];
    return data.map((row) => {
      const next = { ...row };
      if (x !== undefined) {
        const resolvedX = resolveFieldValue(row, x);
        if (resolvedX !== undefined) next[x] = resolvedX;
      }
      yFields.forEach((field) => {
        next[field] = parseNumeric(resolveFieldValue(row, field));
      });
      return next;
    });
  }, [data, x, yFields.join(",")]);

  const displayData = useMemo(() => {
    if (type === "pie" || type === "scatter") return numericData;
    if (!x || !yFields[0]) return numericData;
    return limitCategories(numericData, x, yFields[0]);
  }, [numericData, type, x, yFields]);

  if (!config || !data?.length) {
    return null;
  }

  const axisStyle = { fontFamily: MPL_FONT, fontSize: 11, fill: "#262626" };
  const axisLine = { stroke: "#000000", strokeWidth: 1 };
  const tickLine = { stroke: "#000000", strokeWidth: 1 };

  const renderCustomLegend = (props) => {
    const { payload } = props;
    return (
      <div className="mpl-legend">
        {payload?.map((entry, i) => {
          const isHidden = hiddenKeys.has(entry.dataKey || entry.value);
          return (
            <span
              key={i}
              className={`mpl-legend-item ${isHidden ? "legend-hidden" : ""}`}
              onClick={() => toggleKey(entry.dataKey || entry.value)}
            >
              <span className="mpl-legend-swatch" style={{ background: isHidden ? "#ccc" : entry.color }} />
              <span className="mpl-legend-label" style={{ textDecoration: isHidden ? "line-through" : "none", opacity: isHidden ? 0.5 : 1 }}>
                {entry.value}
              </span>
            </span>
          );
        })}
      </div>
    );
  };

  // ── PIE CHART ──────────────────────────────────────────────────────────
  if (type === "pie") {
    const total = displayData.reduce((sum, d) => sum + parseNumeric(d[yFields[0]]), 0);

    const rawSlices = displayData.map((d) => ({
      name: String(d[x]),
      value: parseNumeric(d[yFields[0]]),
    }));

    // Aggregate any slice under 1% of the total into "Other" — matplotlib
    // pie charts become unreadable past a dozen or so labeled wedges, and
    // this is exactly the grouping a careful analyst would do by hand.
    // Only do this when the total is actually meaningful — if total is 0
    // (e.g. every value failed to parse), grouping-by-percentage would
    // collapse every real slice into a single, valueless "Other" bucket
    // instead of surfacing the problem.
    let allPieData;
    if (total > 0) {
      const significant = rawSlices.filter((s) => s.value / total >= 0.01);
      const tiny = rawSlices.filter((s) => s.value / total < 0.01);
      allPieData = tiny.length > 0
        ? [...significant, { name: `Other (${tiny.length})`, value: tiny.reduce((s, d) => s + d.value, 0) }]
        : significant;
    } else {
      allPieData = rawSlices;
    }

    if (total <= 0) {
      return (
        <div className="mpl-chart-wrapper" ref={chartRef}>
          {title && <h3 className="mpl-title">{title}</h3>}
          <div className="mpl-chart-empty">
            Couldn't read numeric values for this chart. The data may not match the expected columns.
          </div>
        </div>
      );
    }

    const visiblePieData = allPieData.filter((d) => !hiddenKeys.has(d.name));

    return (
      <div className="mpl-chart-wrapper" ref={chartRef}>
        {title && <h3 className="mpl-title">{title}</h3>}
        <div className="mpl-plot-area" style={{ width: "100%", height: 380 }}>
          <ResponsiveContainer>
            <PieChart>
              <Tooltip
                contentStyle={{ fontFamily: MPL_FONT, fontSize: 12, border: "1px solid #000", borderRadius: 2 }}
                formatter={(value) => formatAxisNumber(value)}
              />
              <Pie
                data={visiblePieData}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                outerRadius={120}
                stroke="#ffffff"
                strokeWidth={1}
                isAnimationActive={true}
                animationBegin={0}
                animationDuration={500}
                animationEasing="ease-out"
                label={({ name, percent }) => {
                  const short = name && name.length > 16 ? name.slice(0, 16) + "…" : name;
                  return `${short} (${(percent * 100).toFixed(1)}%)`;
                }}
                labelLine={{ stroke: "#666", strokeWidth: 1 }}
              >
                {visiblePieData.map((entry, i) => {
                  const origIdx = allPieData.findIndex((d) => d.name === entry.name);
                  return (
                    <Cell
                      key={`cell-${i}`}
                      fill={palette[origIdx % palette.length]}
                      style={{ cursor: "pointer", transition: "opacity 0.3s ease" }}
                    />
                  );
                })}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="mpl-legend">
          {allPieData.map((entry, i) => {
            const isHidden = hiddenKeys.has(entry.name);
            return (
              <span
                key={i}
                className={`mpl-legend-item ${isHidden ? "legend-hidden" : ""}`}
                onClick={() => toggleKey(entry.name)}
              >
                <span className="mpl-legend-swatch" style={{ background: isHidden ? "#ccc" : palette[i % palette.length] }} />
                <span
                  className="mpl-legend-label"
                  title={entry.name}
                  style={{ textDecoration: isHidden ? "line-through" : "none", opacity: isHidden ? 0.5 : 1 }}
                >
                  {entry.name && entry.name.length > 30 ? entry.name.slice(0, 30) + "…" : entry.name}
                </span>
              </span>
            );
          })}
        </div>
      </div>
    );
  }

  // ── NON-PIE CHARTS ────────────────────────────────────────────────────
  const manyCategories = displayData.length > 8;
  const xAxisProps = manyCategories
    ? { angle: -40, textAnchor: "end", height: 90, interval: 0 }
    : {};

  const renderChart = () => {
    switch (type) {
      case "bar":
        return (
          <BarChart data={displayData} margin={{ top: 24, right: 24, left: 8, bottom: manyCategories ? 60 : 24 }} {...options}>
            <CartesianGrid stroke="#d0d0d0" strokeDasharray="0" vertical={false} />
            <XAxis dataKey={x} tick={{ ...axisStyle, ...xAxisProps }} axisLine={axisLine} tickLine={tickLine} {...xAxisProps} />
            <YAxis tick={axisStyle} axisLine={axisLine} tickLine={tickLine} tickFormatter={formatAxisNumber} />
            <Tooltip
              contentStyle={{ fontFamily: MPL_FONT, fontSize: 12, border: "1px solid #000", borderRadius: 2 }}
              formatter={(value) => formatAxisNumber(value)}
            />
            <Legend content={renderCustomLegend} onClick={handleLegendClick} />
            {yFields.map((field, i) => (
              <Bar
                key={field}
                dataKey={field}
                fill={palette[i % palette.length]}
                stroke="#000000"
                strokeWidth={0.75}
                hide={hiddenKeys.has(field)}
                isAnimationActive={true}
                animationDuration={500}
                animationEasing="ease-out"
              >
                {yFields.length === 1 && displayData.length <= 20 && (
                  <LabelList dataKey={field} position="top" formatter={formatAxisNumber} style={{ fontFamily: MPL_FONT, fontSize: 10, fill: "#262626" }} />
                )}
              </Bar>
            ))}
          </BarChart>
        );

      case "line":
        return (
          <LineChart data={displayData} margin={{ top: 24, right: 24, left: 8, bottom: manyCategories ? 60 : 24 }} {...options}>
            <CartesianGrid stroke="#d0d0d0" strokeDasharray="0" vertical={false} />
            <XAxis dataKey={x} tick={{ ...axisStyle, ...xAxisProps }} axisLine={axisLine} tickLine={tickLine} {...xAxisProps} />
            <YAxis tick={axisStyle} axisLine={axisLine} tickLine={tickLine} tickFormatter={formatAxisNumber} />
            <Tooltip contentStyle={{ fontFamily: MPL_FONT, fontSize: 12, border: "1px solid #000", borderRadius: 2 }} formatter={(value) => formatAxisNumber(value)} />
            <Legend content={renderCustomLegend} onClick={handleLegendClick} />
            {yFields.map((field, i) => (
              <Line
                key={field}
                type="linear"
                dataKey={field}
                stroke={palette[i % palette.length]}
                strokeWidth={1.5}
                dot={{ r: 3, strokeWidth: 1, fill: palette[i % palette.length] }}
                hide={hiddenKeys.has(field)}
                isAnimationActive={true}
                animationDuration={500}
                animationEasing="ease-out"
              />
            ))}
          </LineChart>
        );

      case "area":
        return (
          <AreaChart data={displayData} margin={{ top: 24, right: 24, left: 8, bottom: manyCategories ? 60 : 24 }} {...options}>
            <CartesianGrid stroke="#d0d0d0" strokeDasharray="0" vertical={false} />
            <XAxis dataKey={x} tick={{ ...axisStyle, ...xAxisProps }} axisLine={axisLine} tickLine={tickLine} {...xAxisProps} />
            <YAxis tick={axisStyle} axisLine={axisLine} tickLine={tickLine} tickFormatter={formatAxisNumber} />
            <Tooltip contentStyle={{ fontFamily: MPL_FONT, fontSize: 12, border: "1px solid #000", borderRadius: 2 }} formatter={(value) => formatAxisNumber(value)} />
            <Legend content={renderCustomLegend} onClick={handleLegendClick} />
            {yFields.map((field, i) => (
              <Area
                key={field}
                type="linear"
                dataKey={field}
                stroke={palette[i % palette.length]}
                strokeWidth={1.5}
                fill={palette[i % palette.length]}
                fillOpacity={hiddenKeys.has(field) ? 0 : 0.35}
                hide={hiddenKeys.has(field)}
                isAnimationActive={true}
                animationDuration={500}
                animationEasing="ease-out"
              />
            ))}
          </AreaChart>
        );

      case "scatter":
        return (
          <ScatterChart margin={{ top: 24, right: 24, left: 8, bottom: 24 }} {...options}>
            <CartesianGrid stroke="#d0d0d0" strokeDasharray="0" />
            <XAxis dataKey={x} name={x} tick={axisStyle} axisLine={axisLine} tickLine={tickLine} />
            <YAxis dataKey={yFields[0]} name={yFields[0]} tick={axisStyle} axisLine={axisLine} tickLine={tickLine} tickFormatter={formatAxisNumber} />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} contentStyle={{ fontFamily: MPL_FONT, fontSize: 12, border: "1px solid #000", borderRadius: 2 }} />
            <Legend content={renderCustomLegend} onClick={handleLegendClick} />
            {yFields.map((field, i) => (
              <Scatter
                key={field}
                name={field}
                data={hiddenKeys.has(field) ? [] : displayData}
                fill={palette[i % palette.length]}
                stroke="#000000"
                strokeWidth={0.5}
                shape="circle"
                xAxisId={0}
                yAxisId={0}
                dataKey={field}
                isAnimationActive={true}
                animationDuration={500}
              />
            ))}
          </ScatterChart>
        );

      default:
        return <div>Unsupported chart type: {type}</div>;
    }
  };

  return (
    <div className="mpl-chart-wrapper" ref={chartRef}>
      {title && <h3 className="mpl-title">{title}</h3>}
      <div className="mpl-plot-area" style={{ width: "100%", height: 420 }}>
        <ResponsiveContainer>{renderChart()}</ResponsiveContainer>
      </div>
    </div>
  );
}
