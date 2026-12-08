/**
 * echarts 按需注册（全站共用一份）。
 *
 * 此前 Statistics.vue 和 views/student/Scores.vue 写的是 `import 'echarts'`（整库入口），
 * 而 Dashboard.vue 用的是 `echarts/core`（按需入口）。两个入口模块各自带一套内部代码，
 * 构建后 echarts 被打成两个 chunk（gzip 186KB + 163KB），同一个库进包两遍。
 *
 * 这里集中注册全站真正用到的模块，三个图表页共用同一份实例。
 * 新增图表类型时在下面补一行，不要退回 `import 'echarts'`。
 *
 * 当前用法（已全量核对，无 dataZoom / toolbox / visualMap）：
 *   - 折线：学生成绩趋势、统计分析个人追踪、驾驶舱趋势
 *   - 饼图 / 雷达：驾驶舱
 *   - 条形图：驾驶舱、统计分析
 *   - 散点：签到出勤总览（各班请假率哑铃图，含 markLine 连线与全校均值线）
 */
import { use } from 'echarts/core'
import { LineChart, PieChart, RadarChart, BarChart, ScatterChart } from 'echarts/charts'
import {
  TitleComponent,
  TooltipComponent,
  GridComponent,
  LegendComponent,
  PolarComponent,
  RadarComponent,
  MarkLineComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([
  LineChart,
  PieChart,
  RadarChart,
  BarChart,
  ScatterChart,
  TitleComponent,
  TooltipComponent,
  GridComponent,
  LegendComponent,
  PolarComponent,
  RadarComponent,
  MarkLineComponent,
  CanvasRenderer
])
