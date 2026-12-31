// ECharts with only what the app draws: the whole library was one 1.1 MB file
// every chart page loaded. A chart that needs another kind (a new series type,
// say) adds it here, or it draws nothing (ECharts says which in the console).
import * as echarts from 'echarts/core';
import { BarChart, LineChart, PieChart, SankeyChart, SunburstChart } from 'echarts/charts';
import { GraphicComponent, GridComponent, LegendComponent, TitleComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import ReactEChartsCore from 'echarts-for-react/lib/core';
import type { EChartsReactProps } from 'echarts-for-react/lib/types';

echarts.use([
  BarChart, LineChart, PieChart, SankeyChart, SunburstChart,
  GraphicComponent, GridComponent, LegendComponent, TitleComponent, TooltipComponent,
  CanvasRenderer,
]);

export default function ReactECharts(props: Omit<EChartsReactProps, 'echarts'>) {
  return <ReactEChartsCore echarts={echarts} {...props} />;
}
