import ReactECharts from 'echarts-for-react';
import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { fmtMoney } from '../lib/format';
import { profileColors } from '../lib/profileColors';
import type { ProfileOverview, TransferFlow } from '../lib/types';
import { ChartTypeToggle } from './ChartTypeToggle';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const ROW = 56; // height per profile in the taller column
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const plural = (n: number) => `${n} transfer${n === 1 ? '' : 's'}`;

/** Money moved between the account's profiles in the period: senders on the
 *  left, receivers on the right, each band as wide as the money. Each profile
 *  keeps the colour of its card. As a table too; only as a table when the
 *  profiles keep different currencies, since widths couldn't be compared. */
export function TransferFlowChart({ flows, profiles }: { flows: TransferFlow[]; profiles: ProfileOverview[] }) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const colors = profileColors(isDark);
  const sameCurrency = new Set(profiles.map((p) => p.currency.code)).size === 1;
  const [chosen, setChosen] = useState('flow');
  const form = sameCurrency ? chosen : 'table';
  const colorOf = (name: string) => colors[profiles.findIndex((p) => p.name === name)] ?? t.muted;

  const senders = [...new Set(flows.map((f) => f.from))];
  const receivers = [...new Set(flows.map((f) => f.to))];
  const option = useMemo<EChartsOption>(() => {
    const sum = (key: 'from' | 'to', name: string) => flows.filter((f) => f[key] === name).reduce((s, f) => s + f.total, 0);
    const money = (v: number) => fmtMoney(v, flows[0]?.currency);
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        trigger: 'item', confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text },
        formatter: (p: unknown) => {
          const { dataType, data } = p as { dataType: string; data: { flow?: TransferFlow; side?: 'from' | 'to'; profile?: string } };
          if (dataType === 'edge' && data.flow) {
            const f = data.flow;
            return `${esc(f.from)} → ${esc(f.to)}<br/><b>${money(f.total)}</b> in ${plural(f.count)}<br/>`
              + f.items.map((i) => `<span style="color:${t.muted}">${i.date}</span> ${esc(i.description)} ${money(i.amount)}`).join('<br/>')
              + (f.count > f.items.length ? `<br/><span style="color:${t.muted}">and ${f.count - f.items.length} more</span>` : '');
          }
          return data.profile ? `${esc(data.profile)}<br/>${data.side === 'from' ? 'Moved out' : 'Moved in'} <b>${money(sum(data.side!, data.profile))}</b>` : '';
        },
      },
      series: [{
        type: 'sankey', left: 130, right: 130, top: 8, bottom: 8,
        nodeWidth: 12, nodeGap: 14, layoutIterations: 0, draggable: false,
        emphasis: { focus: 'adjacency' },
        lineStyle: { color: 'source', opacity: 0.35, curveness: 0.5 },
        data: [
          ...senders.map((name) => ({
            name: `from:${name}`, profile: name, side: 'from', itemStyle: { color: colorOf(name), borderWidth: 0 },
            label: { position: 'left' as const, color: t.text, formatter: `${name}\n{m|${money(sum('from', name))} out}` },
          })),
          ...receivers.map((name) => ({
            name: `to:${name}`, profile: name, side: 'to', itemStyle: { color: colorOf(name), borderWidth: 0 },
            label: { position: 'right' as const, color: t.text, formatter: `${name}\n{m|${money(sum('to', name))} in}` },
          })),
        ],
        links: flows.map((f) => ({ source: `from:${f.from}`, target: `to:${f.to}`, value: f.total, flow: f })),
        label: { rich: { m: { color: t.muted, fontSize: 11, lineHeight: 16 } } },
      }],
    } as EChartsOption;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flows, profiles, isDark]);

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="text-sm font-semibold">Money moved between profiles</CardTitle>
          {flows.length > 0 && (
            <p className="mt-1 text-xs text-muted-foreground">
              {sameCurrency ? 'From the left to the right; the wider the band, the more money. Hover for the transfers.'
                : 'The profiles keep different currencies, so each amount is in the sending profile’s.'}
            </p>
          )}
        </div>
        {flows.length > 0 && sameCurrency && (
          <ChartTypeToggle value={form} onChange={setChosen} options={[{ type: 'flow', label: 'Flow' }, { type: 'table', label: 'Table' }]} />
        )}
      </CardHeader>
      <CardContent>
        {flows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No transfers in this period. Mark one with ⇄ on the Transactions page.</p>
        ) : form === 'flow' ? (
          <ReactECharts option={option} className="w-full" style={{ height: Math.max(senders.length, receivers.length) * ROW + 16 }} notMerge />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>From</TableHead>
                <TableHead>To</TableHead>
                <TableHead className="text-right">Transfers</TableHead>
                <TableHead className="text-right">Total</TableHead>
                <TableHead>Latest</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {flows.map((f) => (
                <TableRow key={`${f.from}>${f.to}`}>
                  <TableCell>{f.from}</TableCell>
                  <TableCell>{f.to}</TableCell>
                  <TableCell className="text-right tabular-nums">{f.count}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtMoney(f.total, f.currency)}</TableCell>
                  <TableCell className="text-muted-foreground">{f.items[0] && `${f.items[0].date} · ${f.items[0].description}`}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
