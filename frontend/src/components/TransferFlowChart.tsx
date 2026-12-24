import ReactECharts from 'echarts-for-react';
import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { fmtMoney } from '../lib/format';
import { colorsFor } from '../lib/profileColors';
import type { ProfileOverview, TransferFlow } from '../lib/types';
import { ChartTypeToggle } from './ChartTypeToggle';
import { TransferArrows } from './TransferArrows';
import { TransferPairs } from './TransferPairs';
import { TransferMonths } from './TransferMonths';
import { useLocalStorage } from '../lib/useLocalStorage';
import { useIsDark } from '@/lib/useIsDark';
import { chartTheme } from '@/lib/chartTheme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const ROW = 56; // height per profile in the taller column
const HEAD = 30; // the Sent and Received headings above the columns
const SIDE = 140; // room for the labels beside each column
const SIDE_NARROW = 104; // the same on a phone
const FORMS = [{ type: 'arrows', label: 'Arrows' }, { type: 'pairs', label: 'Pairs' }, { type: 'months', label: 'Monthly' },
  { type: 'flow', label: 'Flow' }, { type: 'table', label: 'Table' }];
const HINTS: Record<string, string> = {
  arrows: 'Each arrow points from the profile that sent the money to the one that got it; the thicker, the more. Hover for the transfers.',
  pairs: 'Each sender and receiver, the most money first. Hover a row for the latest transfers.',
  months: 'How much moved each month, coloured by the profile that got it.',
  flow: 'Each band runs from the profile that sent the money to the one that got it; the wider, the more. Hover for the transfers.',
};
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const plural = (n: number) => `${n} transfer${n === 1 ? '' : 's'}`;

/** Money moved between the account's profiles in the period. First as arrows
 *  (TransferArrows), where money passed along, A to B to C, reads too. As a flow: senders on the left, receivers on the right, each band as wide as the money and shading
 *  from the sender's colour into the receiver's, so it reads which way the
 *  money went. Each profile keeps the colour of its card. As a table too; only as a table when the
 *  profiles keep different currencies, since widths couldn't be compared. */
export function TransferFlowChart({ flows, profiles }: { flows: TransferFlow[]; profiles: ProfileOverview[] }) {
  const isDark = useIsDark();
  const t = chartTheme(isDark);
  const sameCurrency = new Set(profiles.map((p) => p.currency.code)).size === 1;
  const [chosen, setChosen] = useLocalStorage('account.transfers.view', 'arrows', { shared: true });
  const form = !sameCurrency ? 'table' : FORMS.some((f) => f.type === chosen) ? chosen : 'arrows';
  const colorOf = colorsFor(profiles, isDark);

  const side = window.innerWidth < 640 ? SIDE_NARROW : SIDE;
  const senders = [...new Set(flows.map((f) => f.from))];
  const receivers = [...new Set(flows.map((f) => f.to))];
  const sum = (key: 'from' | 'to', name: string) => flows.filter((f) => f[key] === name).reduce((s, f) => s + f.total, 0);
  const money = (v: number) => fmtMoney(v, flows[0]?.currency);
  const edgeTip = (f: TransferFlow) => `${esc(f.from)} → ${esc(f.to)}<br/><b>${money(f.total)}</b> in ${plural(f.count)}<br/>`
    + f.items.map((i) => `<span style="color:${t.muted}">${i.date}</span> ${esc(i.description)} ${money(i.amount)}`).join('<br/>')
    + (f.count > f.items.length ? `<br/><span style="color:${t.muted}">and ${f.count - f.items.length} more</span>` : '');
  const tooltip = { trigger: 'item' as const, confine: true, backgroundColor: t.tooltipBg, borderColor: t.tooltipBorder, textStyle: { color: t.text } };

  // Only the profiles that moved money, in the cards' order.
  const ringNames = profiles.map((p) => p.name).filter((n) => flows.some((f) => f.from === n || f.to === n));
  const nodeTip = (n: string) => `${esc(n)}<br/>Moved out <b>${money(sum('from', n))}</b><br/>Moved in <b>${money(sum('to', n))}</b>`;

  const option = useMemo<EChartsOption>(() => {
    return {
      backgroundColor: 'transparent',
      textStyle: { color: t.text },
      tooltip: {
        ...tooltip,
        formatter: (p: unknown) => {
          const { dataType, data } = p as { dataType: string; data: { flow?: TransferFlow; side?: 'from' | 'to'; profile?: string } };
          if (dataType === 'edge' && data.flow) return edgeTip(data.flow);
          return data.profile ? `${esc(data.profile)}<br/>${data.side === 'from' ? 'Moved out' : 'Moved in'} <b>${money(sum(data.side!, data.profile))}</b>` : '';
        },
      },
      // Which way: a heading over each column.
      graphic: [
        { type: 'text', left: 0, top: 4, style: { text: 'Sent', fill: t.muted, fontSize: 11, fontWeight: 600 } },
        { type: 'text', right: 0, top: 4, style: { text: 'Received', fill: t.muted, fontSize: 11, fontWeight: 600 } },
      ],
      series: [{
        type: 'sankey', left: side, right: side, top: HEAD, bottom: 8,
        nodeWidth: 10, nodeGap: 16, layoutIterations: 0, draggable: false,
        emphasis: { focus: 'adjacency', lineStyle: { opacity: 0.7 } },
        lineStyle: { color: 'gradient', opacity: 0.45, curveness: 0.5 },
        data: [
          ...senders.map((name) => ({
            name: `from:${name}`, profile: name, side: 'from', itemStyle: { color: colorOf(name), borderWidth: 0, borderRadius: 3 },
            label: { position: 'left' as const, color: t.text, formatter: `${name}\n{m|${money(sum('from', name))} out →}` },
          })),
          ...receivers.map((name) => ({
            name: `to:${name}`, profile: name, side: 'to', itemStyle: { color: colorOf(name), borderWidth: 0, borderRadius: 3 },
            label: { position: 'right' as const, color: t.text, formatter: `${name}\n{m|→ ${money(sum('to', name))} in}` },
          })),
        ],
        links: flows.map((f) => ({ source: `from:${f.from}`, target: `to:${f.to}`, value: f.total, flow: f })),
        label: { rich: { m: { color: t.muted, fontSize: 11, lineHeight: 16 } } },
      }],
    } as EChartsOption;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flows, profiles, isDark, side]);

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="text-sm font-semibold">Money moved between profiles</CardTitle>
          {flows.length > 0 && (
            <p className="mt-1 text-xs text-muted-foreground">
              {!sameCurrency ? 'The profiles keep different currencies, so each amount is in the sending profile’s.' : HINTS[form] ?? ''}
            </p>
          )}
        </div>
        {flows.length > 0 && sameCurrency && (
          <ChartTypeToggle value={form} onChange={setChosen} options={FORMS} />
        )}
      </CardHeader>
      <CardContent>
        {flows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No transfers in this period. Mark one with ⇄ on the Transactions page.</p>
        ) : form === 'arrows' ? (
          <TransferArrows flows={flows} names={ringNames} colorOf={colorOf} money={money} theme={t}
            tip={{ flow: edgeTip, node: nodeTip }} />
        ) : form === 'pairs' ? (
          <TransferPairs flows={flows} colorOf={colorOf} money={money} />
        ) : form === 'months' ? (
          <TransferMonths flows={flows} colorOf={colorOf} money={money} theme={t} />
        ) : form === 'flow' ? (
          <ReactECharts option={option} className="w-full" style={{ height: Math.max(senders.length, receivers.length) * ROW + HEAD + 8 }} notMerge />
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
