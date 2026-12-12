import React, { useEffect, useMemo, useRef } from 'react';
import * as echarts from 'echarts';
import { Machine, RunResult } from '../contracts/models';
import { DAY_MINUTES, REGULAR_SHIFT_DURATION } from '../utils/schedulingEngine';

interface OptimizationChartsProps {
  machines: Machine[];
  result: RunResult;
  isDark: boolean;
}

const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];

export const OptimizationCharts: React.FC<OptimizationChartsProps> = ({
  machines,
  result,
  isDark,
}) => {
  const heatmapRef = useRef<HTMLDivElement>(null);
  const bottleneckRef = useRef<HTMLDivElement>(null);

  const { heatmapData, bottleneckSeries } = useMemo(() => {
    const heat: Array<[number, number, number]> = [];
    const totalBusyByMachine: number[] = [];

    machines.forEach((m, mIdx) => {
      let machineTotal = 0;
      DAY_LABELS.forEach((_, dIdx) => {
        const dayStart = dIdx * DAY_MINUTES;
        const dayEnd = (dIdx + 1) * DAY_MINUTES;
        const dayBusy = result.scheduled_ops
          .filter(
            (op) =>
              op.machine_id === m.machine_id &&
              op.start_min >= dayStart &&
              op.start_min < dayEnd
          )
          .reduce((sum, op) => sum + op.duration_min, 0);
        machineTotal += dayBusy;
        const pct = Math.min(100, Math.round((dayBusy / REGULAR_SHIFT_DURATION) * 100));
        heat.push([dIdx, mIdx, pct]);
      });
      totalBusyByMachine.push(Math.round((machineTotal / 60) * 10) / 10);
    });

    return { heatmapData: heat, bottleneckSeries: totalBusyByMachine };
  }, [machines, result]);

  useEffect(() => {
    if (!heatmapRef.current || !bottleneckRef.current) return;

    const heatChart = echarts.init(heatmapRef.current);
    const barChart = echarts.init(bottleneckRef.current);

    const textColor = isDark ? '#CBD5E1' : '#334155';
    const splitLineColor = isDark ? '#1E293B' : '#E2E8F0';
    const tooltipBg = isDark ? '#0F172A' : '#FFFFFF';
    const tooltipBorder = isDark ? '#334155' : '#CBD5E1';

    heatChart.setOption({
      tooltip: {
        position: 'top',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        textStyle: { color: textColor, fontSize: 12 },
        formatter: (params: { value: [number, number, number] }) => {
          const [dIdx, mIdx, val] = params.value;
          const m = machines[mIdx];
          return `${m?.machine_id} · ${m?.name}<br/>${DAY_LABELS[dIdx]} Load: <b>${val}%</b>`;
        },
      },
      grid: { top: 16, bottom: 32, left: 112, right: 24 },
      xAxis: {
        type: 'category',
        data: DAY_LABELS,
        axisLabel: { color: textColor, fontSize: 11 },
        axisLine: { lineStyle: { color: splitLineColor } },
        splitArea: { show: true },
      },
      yAxis: {
        type: 'category',
        data: machines.map((m) => `${m.machine_id} ${m.name.split(' ')[0]}`),
        axisLabel: { color: textColor, fontSize: 11 },
        axisLine: { lineStyle: { color: splitLineColor } },
      },
      visualMap: {
        min: 0,
        max: 100,
        show: false,
        inRange: {
          color: isDark
            ? ['#0F172A', '#1E3A8A', '#1D4ED8', '#D97706', '#DC2626']
            : ['#F8FAFC', '#DBEAFE', '#3B82F6', '#F59E0B', '#DC2626'],
        },
      },
      series: [
        {
          name: 'Utilization %',
          type: 'heatmap',
          data: heatmapData,
          label: {
            show: true,
            formatter: (p: { value: [number, number, number] }) => `${p.value[2]}%`,
            fontSize: 10,
            fontFamily: 'JetBrains Mono, monospace',
            color: isDark ? '#F8FAFC' : '#0F172A',
          },
          itemStyle: {
            borderColor: isDark ? '#0F172A' : '#FFFFFF',
            borderWidth: 2,
            borderRadius: 4,
          },
        },
      ],
    });

    const maxHours = Math.max(25, ...bottleneckSeries);
    barChart.setOption({
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        textStyle: { color: textColor, fontSize: 12 },
        formatter: (params: Array<{ name: string; value: number }>) => {
          const item = params[0];
          return `${item.name}<br/>Scheduled Runtime: <b>${item.value} hrs</b>`;
        },
      },
      grid: { top: 20, bottom: 28, left: 112, right: 28 },
      xAxis: {
        type: 'value',
        max: Math.ceil(maxHours / 5) * 5,
        axisLabel: { color: textColor, fontSize: 11, formatter: '{value}h' },
        splitLine: { lineStyle: { color: splitLineColor } },
      },
      yAxis: {
        type: 'category',
        data: machines.map((m) => `${m.machine_id} ${m.name.split(' ')[0]}`),
        axisLabel: { color: textColor, fontSize: 11 },
        axisLine: { lineStyle: { color: splitLineColor } },
      },
      series: [
        {
          type: 'bar',
          barWidth: 16,
          data: bottleneckSeries.map((val) => ({
            value: val,
            itemStyle: {
              borderRadius: [0, 4, 4, 0],
              color: val >= 14 ? '#B45309' : '#1D4ED8',
            },
          })),
          label: {
            show: true,
            position: 'right',
            formatter: '{c}h',
            fontSize: 10,
            fontFamily: 'JetBrains Mono, monospace',
            color: textColor,
          },
        },
      ],
    });

    const handleResize = () => {
      heatChart.resize();
      barChart.resize();
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      heatChart.dispose();
      barChart.dispose();
    };
  }, [machines, heatmapData, bottleneckSeries, isDark]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <section
        aria-label="Machine Utilization Heatmap"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5"
      >
        <div className="mb-2">
          <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
            Resource Utilization Heatmap (ECharts)
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Daily shift load % per work center across the 5-day planning horizon.
          </p>
        </div>
        <div ref={heatmapRef} className="w-full h-64" />
      </section>

      <section
        aria-label="Machine Bottleneck Load Chart"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5"
      >
        <div className="mb-2">
          <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
            Bottleneck Capacity Load (Hours Scheduled)
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Amber highlights high-load bottleneck cells (≥14h) requiring careful sequencing.
          </p>
        </div>
        <div ref={bottleneckRef} className="w-full h-64" />
      </section>
    </div>
  );
};
