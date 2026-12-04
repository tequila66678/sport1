<template>
  <div class="stats-page">
    <el-button text @click="$router.push('/admin/dashboard')" class="back-btn">← 返回仪表盘</el-button>
    <button v-if="cameFromEntry" class="return-entry" @click="router.back()">← 返回成绩录入</button>
    <h3 style="margin:8px 0 12px">统计分析</h3>
    <el-tabs v-model="activeTab" @tab-change="onTabChange">
      <!-- ============================================
           TAB: 各班对比（默认主页）
           ============================================ -->
      <el-tab-pane label="各班对比" name="comparison">
        <div class="ctx-note"><span class="ctx-dot"></span> {{ comparisonNote }}</div>
        <div class="basis-row">
          <el-radio-group v-model="comparisonBasis" size="small" @change="loadComparison">
            <el-radio-button value="recent">近期状态</el-radio-button>
            <el-radio-button value="pb">PB 个人最好</el-radio-button>
          </el-radio-group>
          <span class="basis-hint">{{ comparisonBasis === 'pb' ? '取历史最高，不看成绩时间' : '近一月最好，超期取最近一次' }}</span>
        </div>
        <el-select v-model="comparisonEventIds" multiple placeholder="中考满分 · 按单项筛选" @change="onComparisonChange" style="width:100%;margin-bottom:12px" size="default" collapse-tags>
          <el-option v-for="o in comparisonEventOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>

        <div v-if="comparisonGroups && comparisonGroups.length">
          <div v-for="g in comparisonGroups" :key="g.grade" class="grade-block">
            <div class="grade-label">
              <span class="grade-dot"></span>{{ g.grade }}
              <span class="group-meta">· {{ g.count }} 个班 · 年级平均 {{ g.avg }} 分 · 年级名次 {{ g.rank }}/{{ g.total }}</span>
            </div>
            <div class="cmp-table-wrap">
              <table class="cmp-table">
                <thead><tr>
                  <th>年级</th><th>班级</th><th>年级名次</th>
                  <th>人数</th><th>男/女</th><th>有成绩</th><th>缺考</th>
                  <th>平均分(/{{ comparisonScale }})</th>
                  <th v-for="b in comparisonBands" :key="b">{{ b }}</th>
                  <th>满分率</th>
                </tr></thead>
                <tbody>
                  <tr v-for="c in g.classes" :key="c.class_id">
                    <td>{{ g.grade }}</td>
                    <td class="cmp-code">{{ c.code }}</td>
                    <td><span class="cmp-rank" :class="c.gr ? 'r' + c.gr : ''">{{ c.gr ? c.gr + '/' + g.count : '-' }}</span></td>
                    <td>{{ c.n }}</td>
                    <td>{{ c.m }}/{{ c.f }}</td>
                    <td>{{ c.ok }}</td>
                    <td :class="{ 'absent-warn': c.abs }">{{ c.abs }}</td>
                    <td>{{ c.avg }}</td>
                    <td>{{ c.full }}</td><td>{{ c.d29 }}</td><td>{{ c.d27 }}</td><td>{{ c.dle }}</td>
                    <td><div class="cmp-bar-wrap">
                      <span class="cmp-bar-val">{{ c.rate }}%</span>
                      <span class="cmp-bar-track"><span class="cmp-bar-fill" :style="{ width: Math.min(100, c.rate) + '%' }"></span></span>
                    </div></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">暂无数据，请先录入成绩</div>
      </el-tab-pane>

      <!-- ============================================
           TAB: 年级对比（初一~初三总览）
           ============================================ -->
      <el-tab-pane label="年级对比" name="grade">
        <div class="ctx-note"><span class="ctx-dot"></span> {{ comparisonNote }}</div>
        <div class="basis-row">
          <el-radio-group v-model="comparisonBasis" size="small" @change="loadComparison">
            <el-radio-button value="recent">近期状态</el-radio-button>
            <el-radio-button value="pb">PB 个人最好</el-radio-button>
          </el-radio-group>
          <span class="basis-hint">{{ comparisonBasis === 'pb' ? '取历史最高，不看成绩时间' : '近一月最好，超期取最近一次' }}</span>
        </div>
        <el-select v-model="comparisonEventIds" multiple placeholder="中考满分 · 按单项筛选" @change="onComparisonChange" style="width:100%;margin-bottom:12px" size="default" collapse-tags>
          <el-option v-for="o in comparisonEventOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>

        <div v-if="gradeSummary && gradeSummary.length" class="cmp-table-wrap">
          <table class="cmp-table grade-table">
            <thead><tr>
              <th>年级</th><th>名次</th>
              <th>班级数</th><th>人数</th><th>男/女</th><th>有成绩</th><th>缺考</th>
              <th>平均分(/{{ comparisonScale }})</th>
              <th v-for="b in comparisonBands" :key="b">{{ b }}</th>
              <th>满分率</th>
            </tr></thead>
            <tbody>
              <tr v-for="g in gradeSummary" :key="g.grade">
                <td class="cmp-code">{{ g.grade }}</td>
                <td><span class="cmp-rank" :class="'r' + g.rank">{{ g.rank }}</span></td>
                <td>{{ g.classes_count }}</td>
                <td>{{ g.n }}</td>
                <td>{{ g.m }}/{{ g.f }}</td>
                <td>{{ g.ok }}</td>
                <td :class="{ 'absent-warn': g.abs }">{{ g.abs }}</td>
                <td>{{ g.avg }}</td>
                <td>{{ g.full }}</td><td>{{ g.d29 }}</td><td>{{ g.d27 }}</td><td>{{ g.dle }}</td>
                <td><div class="cmp-bar-wrap">
                  <span class="cmp-bar-val">{{ g.rate }}%</span>
                  <span class="cmp-bar-track"><span class="cmp-bar-fill" :style="{ width: Math.min(100, g.rate) + '%' }"></span></span>
                </div></td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- 原有年级风险分析：按年级分别展示薄弱项与风险班级 -->
        <div v-if="gradeStatsList && gradeStatsList.length" style="margin-top:20px">
          <div v-for="g in gradeStatsList" :key="g.grade" class="grade-block">
            <div class="grade-label"><span class="grade-dot"></span>{{ g.grade }} · 风险分析</div>
            <div class="risk-grid" v-if="g.risk_events?.length || g.risk_classes?.length">
              <div class="risk-card" v-if="g.risk_events?.length">
                <div class="risk-hd">风险项目</div>
                <div class="risk-list">
                  <div class="risk-row" v-for="(e, i) in g.risk_events" :key="e.event_id">
                    <span class="risk-rank">{{ i + 1 }}</span>
                    <div class="risk-info"><div class="risk-name">{{ e.event_name }}</div></div>
                    <span :class="['risk-value', e.avg_score < 6 ? 'low' : 'mid']">{{ e.avg_score }}</span>
                  </div>
                </div>
              </div>
              <div class="risk-card" v-if="g.risk_classes?.length">
                <div class="risk-hd">风险班级</div>
                <div class="risk-list">
                  <div class="risk-row" v-for="(c, i) in g.risk_classes" :key="c.class_id">
                    <span class="risk-rank">{{ i + 1 }}</span>
                    <div class="risk-info"><div class="risk-name">{{ c.class_name }}</div></div>
                    <span class="risk-value" :class="c.predicted_avg_score < 18 ? 'low' : 'mid'">{{ c.predicted_avg_score }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div v-if="!gradeSummary || !gradeSummary.length" class="empty-hint">暂无数据，请先录入成绩</div>
      </el-tab-pane>

      <!-- ============================================
           TAB: 班级详情
           ============================================ -->
      <el-tab-pane label="班级详情" name="class">
        <el-select v-model="statsClassId" placeholder="选择班级" @change="loadClassStats" style="width:100%;margin-bottom:8px" size="default">
          <el-option v-for="c in classes" :key="c.id" :label="c.label" :value="c.id" />
        </el-select>
        <el-select v-model="statsEventIds" multiple placeholder="选择项目（可选）" @change="loadClassStats" style="width:100%;margin-bottom:8px" size="default" collapse-tags>
          <el-option v-for="e in events" :key="e.id" :label="e.name" :value="e.id" />
        </el-select>
        <el-button type="primary" size="small" @click="showExport = true" style="margin-bottom:12px">导出班级成绩</el-button>

        <div v-if="classStats">
          <div class="ctx-note"><span class="ctx-dot"></span> {{ classStats.class_name }} · {{ classStats.total_students }}人在校 · {{ classStats.participants }}人参与</div>

          <div class="section-label">班级核心指标</div>
          <div class="kpi-grid">
            <div class="kpi-card indigo">
              <div class="kpi-label">预测中考均分</div>
              <div class="kpi-value-row"><span class="kpi-value">{{ classStats.predicted_avg_score ?? '--' }}</span><span class="kpi-unit">/ {{ classStats.scale || 30 }}</span></div>
              <div class="kpi-sub">班级均分</div>
            </div>
            <div class="kpi-card gold">
              <div class="kpi-label">🏆 预计中考满分率</div>
              <div class="kpi-value-row"><span class="kpi-value">{{ classStats.full_score_rate }}</span><span class="kpi-unit">%</span></div>
              <div class="kpi-sub">{{ classStats.score_distribution?.[0]?.count ?? 0 }}人满分</div>
            </div>
            <div class="kpi-card amber">
              <div class="kpi-label">⚠ 下滑风险学生</div>
              <div class="kpi-value-row"><span class="kpi-value">{{ classStats.warning_students?.length ?? 0 }}</span><span class="kpi-unit">人</span></div>
              <div class="kpi-sub">需重点关注的个体</div>
            </div>
          </div>

          <div class="risk-grid" style="margin-top:8px">
            <div class="risk-card" v-if="classStats.risk_events?.length">
              <div class="risk-hd">薄弱项目</div>
              <div class="risk-list">
                <div class="risk-row" v-for="(e, i) in classStats.risk_events" :key="e.event_id">
                  <span class="risk-rank" :class="{ top3: i < 3 }">{{ i + 1 }}</span>
                  <div class="risk-info"><div class="risk-name">{{ e.event_name }}</div></div>
                  <span :class="['risk-value', e.avg_score < 6 ? 'low' : 'mid']">{{ e.avg_score }}</span>
                </div>
              </div>
            </div>
            <div class="risk-card" v-if="classStats.warning_students?.length">
              <div class="risk-hd">下滑学生</div>
              <div class="risk-list">
                <div class="student-risk-row" v-for="w in classStats.warning_students" :key="w.student_no">
                  <div :class="['student-avatar-sm', w.student_gender === 'M' ? 'male' : 'female']">{{ w.student_name[0] }}</div>
                  <div class="risk-info">
                    <div class="risk-name">{{ w.student_name }}</div>
                    <div class="risk-meta">{{ w.event_name }}：{{ w.prev_score }} → <span class="score-drop">{{ w.curr_score }}</span></div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Student score matrix table -->
          <div v-if="classScoreTable" class="section-label" style="margin-top:16px">学生成绩明细</div>
          <div v-if="classScoreTable" class="score-table-wrap">
            <el-table :data="classScoreTable.students" stripe size="small" style="width:100%" border
                      class="matrix-table" @row-click="openStudentTrack">
              <el-table-column prop="student_id" label="学号" width="100" fixed />
              <el-table-column label="姓名" width="80" fixed>
                <template #default="{ row }">
                  <span class="stu-link">{{ row.student_name }}</span>
                </template>
              </el-table-column>
              <el-table-column v-for="evt in classScoreTable.events" :key="evt.id" :label="evt.name" min-width="100" align="center">
                <template #default="{ row }">
                  <span v-if="row.scores[evt.id]" class="cell-score" :class="{ 'cell-best': row.scores[evt.id]?.earned_score >= 9 }">
                    <span>{{ row.scores[evt.id]?.earned_score ?? '-' }}</span>
                    <!-- 日期染色而非压暗分数：压暗后会和「无成绩」的灰色 - 撞车，被读成"这项没测" -->
                    <span class="cell-date" :class="{ 'cell-stale': !row.scores[evt.id].in_window }">
                      {{ fmtCellDate(row.scores[evt.id].test_date) }}
                    </span>
                  </span>
                  <span v-else class="cell-empty">-</span>
                </template>
              </el-table-column>
            </el-table>
            <div class="table-hint">* 取近一个月该项目最好成绩，若一个月内未测试则取最近一次成绩 · <span class="hint-stale">琥珀色日期</span>表示超过一个月，显示的是最近一次成绩 · 点击学生行查看「个人追踪」</div>
          </div>
        </div>
        <div v-else class="empty-hint">请选择班级</div>
      </el-tab-pane>

      <!-- ============================================
           TAB: 个人追踪
           ============================================ -->
      <el-tab-pane label="个人追踪" name="student">
        <el-input v-model="studentSearch" placeholder="输入学号或姓名搜索" @change="searchStudent" style="margin-bottom:8px" clearable />
        <el-select v-model="studentEventIds" multiple placeholder="选择项目（可选）" @change="reloadStudentStats" style="width:100%;margin-bottom:8px" collapse-tags>
          <el-option v-for="e in events" :key="e.id" :label="e.name" :value="e.id" />
        </el-select>

        <div v-if="studentStats">
          <div class="student-hd">
            <div class="student-avatar-lg">{{ studentStats.student.name[0] }}</div>
            <div>
              <div class="student-name-lg">{{ studentStats.student.name }}</div>
              <div class="student-meta-lg">{{ studentStats.student.gender === 'M' ? '男' : '女' }} · {{ studentStats.student.student_id }} · {{ studentStats.student.class_grade }}{{ studentStats.student.class_name }}</div>
            </div>
          </div>
          <el-button type="primary" size="small" @click="showExport = true" style="margin-bottom:12px">导出个人成绩</el-button>

          <div class="rec-card">
            <div class="rec-title">🏆 中考推荐（按得分排序）</div>
            <div class="rec-item" v-for="(r, i) in studentStats.recommended_events" :key="r.rank"
                 :class="i === 0 ? 'gold' : i === 1 ? 'silver' : 'bronze'">
              <span class="rec-medal">{{ r.medal }}</span>
              <span class="rec-event">{{ r.event_name }}</span>
              <span class="rec-score">{{ r.score }} 分</span>
            </div>
          </div>

          <v-chart v-if="chartOption" :option="chartOption" style="height:320px;margin-top:12px" autoresize />

          <el-card v-if="studentStats.scores_by_event" style="margin-top:12px">
            <template #header>
              <span>成绩记录</span>
              <span v-if="studentStats.student && studentStats.student.can_edit === false" class="ro-badge">只读 · 非任教班级</span>
            </template>
            <div v-for="(scoreList, eventName) in studentStats.scores_by_event" :key="eventName" style="margin:6px 0">
              <strong>{{ eventName }}</strong>:
              <span v-for="sc in scoreList" :key="sc.id" style="margin-left:6px;font-size:13px">
                {{ sc.raw_value }}（{{ sc.earned_score }}分）{{ sc.test_date }}
                <el-button v-if="studentStats.student && studentStats.student.can_edit !== false" text type="danger" size="small" @click="deleteScore(sc.id)" style="padding:0;margin:0;font-size:11px">×</el-button>
              </span>
            </div>
          </el-card>
        </div>
        <div v-else class="empty-hint">请搜索学生姓名或学号</div>
      </el-tab-pane>
    </el-tabs>

    <ExportDialog v-model="showExport" :classes="classes" :events="events" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../../api'
import ExportDialog from '../../components/ExportDialog.vue'
import VChart from 'vue-echarts'
import '../../echartsSetup'

const activeTab = ref('comparison')
const route = useRoute()
const router = useRouter()
// 从成绩录入页带 from=entry 跳过来时，显示「返回成绩录入」按钮（URL 参数会被消费，这里先记住）
const cameFromEntry = ref(route.query.from === 'entry')
const classes = ref([])
const events = ref([])
const showExport = ref(false)

// School stats

// Grade stats
const gradeEventIds = ref([])
const gradeStatsList = ref(null)
const gradeOptions = computed(() => [...new Set(classes.value.map(c => c.grade))].sort())

// Class comparison（各班对比）
const comparisonEventIds = ref(['zhongkao'])
const comparisonGroups = ref(null)
const gradeSummary = ref(null)
// 档位口径：中考满分 = 30 分制（满分/29-28/27-25/≤25），单项 = 10 分制（满分/8-9/6-7/≤5）
// 取分口径：recent = 近期状态（近一月最好，超期取最近一次）；pb = 个人历史最好
const comparisonBasis = ref('recent')
const comparisonScale = ref(30)
const comparisonBands = ref(['满分', '29-28分', '27-25分', '≤25分'])
const comparisonEventOptions = computed(() => {
  // 中考满分是默认口径，也是最前面一个可选项（与 demo 一致）
  const opts = [{ value: 'zhongkao', label: '中考满分' }]
  const longRunIds = []
  for (const e of events.value) {
    if (e.name.includes('800') || e.name.includes('1000')) { longRunIds.push(e.id); continue }
    opts.push({ value: e.id, label: e.name })
  }
  // 800/1000 合并为「长跑」，紧跟在「中考满分」之后
  if (longRunIds.length) opts.splice(1, 0, { value: 'long-run', label: '长跑', ids: longRunIds })
  return opts
})

/** 中考满分与其他单项互斥：最后选中的那个生效，避免出现「满分 + 单项」这种矛盾组合 */
function onComparisonChange(val) {
  if (val.length > 1) {
    const last = val[val.length - 1]
    comparisonEventIds.value = last === 'zhongkao' ? ['zhongkao'] : val.filter(v => v !== 'zhongkao')
  }
  loadComparison()
}

/** 当前筛选口径的可读名称，用于顶部说明文字 */
const comparisonScopeLabel = computed(() => {
  const vals = comparisonEventIds.value
  if (!vals.length || vals.includes('zhongkao')) return '中考满分'
  return vals.map(v => comparisonEventOptions.value.find(o => o.value === v)?.label || v).join(' + ')
})

/** 取分口径说明，拼进顶部注释 */
const comparisonBasisText = computed(() => (
  comparisonBasis.value === 'pb'
    ? 'PB 个人最好（历史最高，不看成绩时间）'
    : '近期状态（近一月最好，超期取最近一次）'
))

const comparisonNote = computed(() => (
  comparisonScale.value === 30
    ? `中考满分 · ${comparisonBasisText.value} · 中考总分 = 长跑(必考) + 其余最好2项，满分 30`
    : `${comparisonScopeLabel.value}（单项口径）· ${comparisonBasisText.value} · 按该项得分统计，满分 ${comparisonScale.value}`
))

// Class stats
const statsClassId = ref(null)
const statsEventIds = ref([])
const classStats = ref(null)
const classScoreTable = ref(null)

// Student stats
const studentSearch = ref('')
const studentEventIds = ref([])
const studentStats = ref(null)
let currentStudentId = null

onMounted(async () => {
  const [cRes, eRes] = await Promise.all([api.get('/events/classes'), api.get('/events')])
  classes.value = cRes.data.map(c => ({ ...c, label: `${c.grade}${c.name}` }))
  events.value = eRes.data

  // 支持从成绩录入等其它页直达个人追踪：/admin/statistics?student=<内部id>
  const sid = route.query.student ? Number(route.query.student) : null
  if (sid) {
    activeTab.value = 'student'
    currentStudentId = sid
    await loadStudentStats()
    if (studentStats.value?.student) {
      studentSearch.value = studentStats.value.student.student_id
    }
    // 消费掉参数，避免刷新页面时又被拉回个人追踪
    router.replace({ query: {} })
  } else if (['comparison', 'grade', 'class'].includes(String(route.query.tab || ''))) {
    // 驾驶舱快捷入口直达：/admin/statistics?tab=comparison|grade|class
    activeTab.value = String(route.query.tab)
    if (activeTab.value === 'comparison' || activeTab.value === 'grade') await loadComparison()
    if (activeTab.value === 'grade') await loadGradeStats()
    if (activeTab.value === 'class') await loadClassStats()
  } else {
    // 默认主页是各班对比，进入时主动加载
    await loadComparison()
  }
})

function onTabChange(tab) {
  if (tab === 'comparison' || tab === 'grade') loadComparison()
  // 年级对比里的风险分析单独加载（近一年口径）
  if (tab === 'grade') loadGradeStats()
}

async function loadGradeStats() {
  const params = {}
  if (gradeEventIds.value.length) params.event_ids = gradeEventIds.value.join(',')
  const res = await api.get('/scores/grade-stats', { params })
  gradeStatsList.value = res.data
}

async function loadComparison() {
  const ids = []
  for (const v of comparisonEventIds.value) {
    if (v === 'zhongkao') continue  // 中考满分 = 全部项目口径，不传 event_ids
    if (v === 'long-run') {
      const opt = comparisonEventOptions.value.find(o => o.value === 'long-run')
      ids.push(...(opt?.ids || []))
    } else {
      ids.push(v)
    }
  }
  const params = { basis: comparisonBasis.value }
  if (ids.length) params.event_ids = ids.join(',')
  const res = await api.get('/scores/class-comparison', { params })
  comparisonGroups.value = res.data.groups
  gradeSummary.value = res.data.grade_summary
  // 后端按口径返回档位（30 分制 / 10 分制），表头与说明随之切换
  if (res.data.mode) {
    comparisonScale.value = res.data.mode.scale
    comparisonBands.value = res.data.mode.bands
  }
  // 年级对比的风险分析依赖 grade-stats，提前备好数据
  if (gradeStatsList.value === null) loadGradeStats()
}

async function loadClassStats() {
  if (!statsClassId.value) { classStats.value = null; classScoreTable.value = null; return }
  const params = { class_id: statsClassId.value }
  if (statsEventIds.value.length) params.event_ids = statsEventIds.value.join(',')
  const [statsRes, tableRes] = await Promise.all([
    api.get('/scores/class-stats', { params }),
    api.get('/scores/class-score-table', { params: { class_id: statsClassId.value } })
  ])
  classStats.value = statsRes.data
  classScoreTable.value = tableRes.data
}

/** '2026-07-02' → '07-02'：格子里只要月日，配年份反而挤 */
function fmtCellDate(iso) {
  return iso ? iso.slice(5) : ''
}

/** 班级成绩明细里点学生 → 切到「个人追踪」tab 并载入该生 */
function openStudentTrack(row) {
  if (!row?.id) return
  currentStudentId = row.id
  studentSearch.value = row.student_id
  activeTab.value = 'student'
  loadStudentStats()
}

async function searchStudent() {
  if (!studentSearch.value) return
  const res = await api.get('/students', { params: { search: studentSearch.value, page_size: 10 } })
  if (res.data.length > 0) { currentStudentId = res.data[0].id; loadStudentStats() }
}

async function loadStudentStats() {
  const params = {}
  if (studentEventIds.value.length) params.event_ids = studentEventIds.value.join(',')
  const res = await api.get(`/scores/student-stats/${currentStudentId}`, { params })
  studentStats.value = res.data
}

async function deleteScore(scoreId) {
  try { await ElMessageBox.confirm('确定删除这条成绩记录？', '确认删除', { type: 'warning' }) } catch { return }
  await api.delete(`/scores/${scoreId}`)
  ElMessage.success('已删除')
  loadStudentStats()
}

function reloadStudentStats() { if (currentStudentId) loadStudentStats() }

// ===== Trend Charts =====

// ===== Student trend chart (unchanged logic) =====
const chartOption = computed(() => {
  if (!studentStats.value?.scores_by_event) return null
  const data = studentStats.value.scores_by_event
  const eventNames = Object.keys(data).filter(k => {
    return data[k].length >= 2 && data[k].some(s => s.numeric_value != null)
  })
  if (!eventNames.length) return null

  const allDates = new Set()
  const eventData = {}
  for (const name of eventNames) {
    eventData[name] = {}
    for (const s of data[name]) {
      allDates.add(s.test_date)
      eventData[name][s.test_date] = { numeric: s.numeric_value, raw: s.raw_value, score: s.earned_score, unit: s.unit, higher: s.higher_better }
    }
  }
  const dates = [...allDates].sort()
  const colors = ['#4f46e5', '#059669', '#d97706', '#dc2626', '#909399', '#7c3aed', '#36CFC9', '#FF85C0']

  const yAxes = []
  const series = eventNames.map((name, i) => {
    const side = i % 2 === 0 ? 'left' : 'right'
    const offset = Math.floor(i / 2) * 50
    const unit = data[name][0]?.unit || ''
    const higherBetter = data[name][0]?.higher_better
    yAxes.push({
      type: 'value', name: unit, nameTextStyle: { fontSize: 10 },
      position: side, offset: offset || undefined,
      axisLabel: { fontSize: 9 }, splitLine: { show: i === 0 },
      inverse: higherBetter === false
    })
    return {
      name, type: 'line', smooth: true, yAxisIndex: i,
      color: colors[i % colors.length],
      data: dates.map(d => {
        const pt = eventData[name][d]
        return pt ? { value: pt.numeric, raw: pt.raw, score: pt.score } : null
      }),
      label: { show: true, formatter: p => p.data ? `${p.data.raw} (${p.data.score}分)` : '', fontSize: 10 },
      symbol: 'circle', symbolSize: 6
    }
  })

  return {
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const date = params[0]?.axisValue || ''
        let tip = date + '<br/>'
        for (const p of params) {
          if (p.data) {
            const dir = data[p.seriesName]?.[0]?.higher_better ? '越大越好' : '越小越好'
            tip += `${p.marker} ${p.seriesName}: ${p.data.raw} (${p.data.score}分) ${dir}<br/>`
          }
        }
        return tip
      }
    },
    legend: { bottom: 0, type: 'scroll', textStyle: { fontSize: 10 } },
    grid: { left: 45, right: 45, top: 10, bottom: 50 },
    xAxis: { type: 'category', data: dates, axisLabel: { rotate: 30, fontSize: 10 } },
    yAxis: yAxes,
    series
  }
})
</script>

<style scoped>
/* ===== Dark Cockpit Variables ===== */
.stats-page {
  --bg-root: #0c1929; --bg-card: #132238; --bg-hover: #1a2f4a;
  --cyan: #06b6d4; --amber: #f59e0b; --emerald: #10b981; --red: #ef4444;
  --indigo: #818cf8; --gold: #f59e0b;
  --text-a: #f1f5f9; --text-b: #94a3b8; --text-c: #64748b;
  --border: #1e3a5f; --border-sub: #162942;
  background: var(--bg-root); margin: -12px; padding: 20px 24px 40px;
  min-height: calc(100vh - 50px); position: relative;
}
.stats-page::before {
  content: ''; position: absolute; inset: 0;
  background: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.03'/%3E%3C/svg%3E");
  pointer-events: none; z-index: 0;
}
.stats-page > * { position: relative; z-index: 1; }

.back-btn { margin-bottom: 4px; color: var(--text-b); }
h3 { color: var(--text-a); }

/* 从成绩录入跳过来时的返回按钮，悬浮在页面右上角 */
.return-entry {
  position: absolute; top: 16px; right: 24px;
  display: inline-flex; align-items: center; gap: 4px;
  padding: 6px 14px; border-radius: 999px;
  border: 1px solid var(--cyan); color: var(--cyan);
  background: rgba(6, 182, 212, 0.10); cursor: pointer;
  font-size: 13px; font-weight: 600; transition: all 0.2s;
}
.return-entry:hover { background: rgba(6, 182, 212, 0.22); }

/* ===== Element Plus overrides ===== */
.stats-page :deep(.el-tabs__header) { border-bottom-color: var(--border-sub); }
.stats-page :deep(.el-tabs__item) { color: var(--text-b); }
.stats-page :deep(.el-tabs__item.is-active) { color: var(--cyan); }
.stats-page :deep(.el-tabs__active-bar) { background: var(--cyan); }
.stats-page :deep(.el-input__wrapper) {
  background: #0f1e35;
  border: 1px solid var(--border);
  border-radius: 10px;
  box-shadow: none;
}
.stats-page :deep(.el-input.is-focus .el-input__wrapper) {
  border-color: var(--cyan);
  box-shadow: 0 0 0 1px rgba(6,182,212,0.15);
}
.stats-page :deep(.el-input__inner) { color: var(--text-a); }
.stats-page :deep(.el-button--default) { background: transparent; border-color: var(--border); color: var(--text-b); }
.stats-page :deep(.el-card) { background: var(--bg-card); border-color: var(--border-sub); color: var(--text-a); }
.stats-page :deep(.el-card__header) { padding: 10px 16px; font-size: 13px; font-weight: 600; color: var(--text-a); border-bottom-color: var(--border-sub); }
.stats-page :deep(.el-dialog) { background: var(--bg-card); border: 1px solid var(--border); }
.stats-page :deep(.el-dialog__title) { color: var(--text-a); }
.stats-page :deep(.el-pagination button), .stats-page :deep(.el-pager li) { color: var(--text-b); background: transparent; }
.stats-page :deep(.el-pager li.is-active) { background: var(--cyan); color: #fff; }

/* Context note */
.ctx-note {
  display: flex; align-items: center; gap: 8px;
  font-size: 11px; color: var(--text-c); margin-bottom: 16px;
}
.ctx-dot { width: 4px; height: 4px; border-radius: 50%; background: var(--cyan); opacity: 0.5; }

/* 取分口径切换（近期状态 / PB 个人最好） */
.basis-row {
  display: flex; align-items: center; gap: 10px;
  margin-bottom: 10px; flex-wrap: wrap;
}
.basis-hint { font-size: 11px; color: var(--text-c); }

/* Section label */
.section-label {
  font-size: 10.5px; font-weight: 700; color: var(--text-c);
  letter-spacing: 1px; text-transform: uppercase; margin-bottom: 10px;
  display: flex; align-items: center; gap: 8px;
}
.section-label::after { content: ''; flex: 1; height: 1px; background: var(--border-sub); }

/* ===== KPI Grid ===== */
.kpi-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 16px; }
@media (max-width: 900px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 500px) { .kpi-grid { grid-template-columns: 1fr; } }

.kpi-card {
  background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px;
  padding: 20px 22px; position: relative; overflow: hidden; transition: all 0.2s;
}
.kpi-card:hover { box-shadow: 0 4px 20px rgba(0,0,0,0.3); transform: translateY(-1px); }
.kpi-card::before { content: ''; position: absolute; top: 0; left: 14px; right: 14px; height: 3px; border-radius: 0 0 3px 3px; }
.kpi-card.indigo::before { background: var(--indigo); }
.kpi-card.gold::before { background: var(--gold); }
.kpi-card.amber::before { background: var(--amber); }

.kpi-label { font-size: 10.5px; font-weight: 600; letter-spacing: 0.8px; color: var(--text-c); text-transform: uppercase; margin-bottom: 6px; }
.kpi-value-row { display: flex; align-items: baseline; gap: 5px; }
.kpi-value { font-size: 34px; font-weight: 800; letter-spacing: -1px; line-height: 1; }
.kpi-card.indigo .kpi-value { color: var(--indigo); text-shadow: 0 0 20px rgba(129,140,248,0.2); }
.kpi-card.gold .kpi-value { color: var(--gold); text-shadow: 0 0 20px rgba(245,158,11,0.2); }
.kpi-card.amber .kpi-value { color: var(--amber); text-shadow: 0 0 20px rgba(245,158,11,0.2); }
.kpi-unit { font-size: 13px; font-weight: 500; color: var(--text-c); }
.kpi-sub { margin-top: 6px; font-size: 11px; color: var(--text-c); }

/* ===== Charts ===== */
.chart-card {
  background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px;
  padding: 16px 20px 10px;
}
.chart-title { font-size: 13px; font-weight: 600; color: var(--text-a); margin-bottom: 4px; }
.chart-subtitle { font-weight: 400; font-size: 10px; color: var(--text-c); margin-left: 6px; }

/* ===== Risk Grid ===== */
.risk-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
@media (max-width: 768px) { .risk-grid { grid-template-columns: 1fr; } }

.risk-card { background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px; overflow: hidden; }
.risk-hd {
  padding: 14px 20px; border-bottom: 1px solid var(--border-sub);
  font-size: 13px; font-weight: 600; color: var(--text-a);
  display: flex; align-items: center; justify-content: space-between;
}
.risk-badge { padding: 2px 10px; border-radius: 12px; font-size: 10px; font-weight: 700; }
.risk-badge.red { background: rgba(239,68,68,0.15); color: var(--red); }
.risk-badge.amber-bg { background: rgba(245,158,11,0.15); color: var(--amber); }

.risk-list { padding: 4px 0; }
.risk-row { display: flex; align-items: center; gap: 10px; padding: 10px 20px; transition: background 0.15s; }
.risk-row:hover { background: var(--bg-hover); }
.risk-rank { width: 20px; text-align: center; font-size: 11px; font-weight: 700; color: var(--text-c); flex-shrink: 0; }
.risk-rank.top3 { color: var(--amber); }
.risk-info { flex: 1; min-width: 0; }
.risk-name { font-size: 12.5px; font-weight: 600; color: var(--text-a); }
.risk-meta { font-size: 10.5px; color: var(--text-c); margin-top: 1px; }
.risk-meta-inline { font-weight: 400; font-size: 10px; color: var(--text-c); }

.risk-bar-wrap { width: 70px; height: 5px; background: #162942; border-radius: 3px; overflow: hidden; flex-shrink: 0; }
.risk-bar-fill { height: 100%; border-radius: 3px; }
.risk-bar-fill.low { background: var(--red); }
.risk-bar-fill.mid { background: var(--amber); }

.risk-value { width: 42px; text-align: right; flex-shrink: 0; font-size: 12px; font-weight: 600; }
.risk-value.low { color: var(--red); }
.risk-value.mid { color: var(--amber); }

/* Student risk */
.student-risk-row { display: flex; align-items: center; gap: 10px; padding: 10px 20px; transition: background 0.15s; }
.student-risk-row:hover { background: var(--bg-hover); }
.student-avatar-sm {
  width: 26px; height: 26px; border-radius: 50%; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  font-size: 10px; font-weight: 700; color: #fff;
}
.student-avatar-sm.male { background: #818cf8; }
.student-avatar-sm.female { background: #ec4899; }
.score-drop { color: var(--red); font-weight: 600; }

/* ===== Class comparison table ===== */
.group-meta { font-size: 11px; font-weight: 400; color: var(--text-c); margin-left: 6px; }
.cmp-table-wrap { background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px; overflow-x: auto; }
.cmp-table { border-collapse: collapse; width: 100%; min-width: 1180px; font-size: 12px; font-variant-numeric: tabular-nums; }
.cmp-table th {
  background: #0f1e35; color: var(--text-b); font-weight: 600; font-size: 11px;
  padding: 10px 8px; text-align: center; white-space: nowrap; border-bottom: 1px solid var(--border);
}
.cmp-table th:nth-child(1), .cmp-table th:nth-child(2),
.cmp-table td:nth-child(1), .cmp-table td:nth-child(2) { text-align: left; }
.cmp-table td { padding: 9px 8px; text-align: center; border-bottom: 1px solid var(--border-sub); white-space: nowrap; color: var(--text-a); }
.cmp-table tbody tr:last-child td { border-bottom: none; }
.cmp-table tbody tr:nth-child(even) { background: rgba(255,255,255,.015); }
.cmp-table tbody tr:hover { background: var(--bg-hover); }
.cmp-code { color: var(--cyan); font-weight: 600; }
.cmp-rank {
  display: inline-block; min-width: 32px; padding: 2px 7px;
  border-radius: 10px; font-size: 11px; font-weight: 700;
  color: var(--text-b); background: rgba(148,163,184,.12);
}
.cmp-rank.r1 { color: var(--gold); background: rgba(245,158,11,.16); }
.cmp-rank.r2 { color: #cbd5e1; background: rgba(203,213,225,.12); }
.cmp-rank.r3 { color: #d97706; background: rgba(217,119,6,.12); }
.absent-warn { color: var(--red); font-weight: 600; }
.cmp-bar-wrap { display: flex; align-items: center; gap: 7px; min-width: 150px; }
.cmp-bar-val { width: 44px; text-align: right; font-weight: 600; }
.cmp-bar-track { flex: 1; height: 6px; background: #162942; border-radius: 3px; overflow: hidden; }
.cmp-bar-fill { display: block; height: 100%; background: var(--indigo); border-radius: 3px; }

/* Grade block */
.grade-block { margin-bottom: 24px; }
.grade-label {
  font-size: 16px; font-weight: 700; color: var(--text-a);
  margin-bottom: 12px; padding-bottom: 8px;
  border-bottom: 1px solid var(--border-sub);
  display: flex; align-items: center; gap: 8px;
}
.grade-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); }

/* Student header */
.student-hd {
  display: flex; align-items: center; gap: 14px;
  padding: 18px 22px; background: var(--bg-card); border-radius: 14px;
  border: 1px solid var(--border-sub); margin-bottom: 12px;
}
.student-avatar-lg {
  width: 44px; height: 44px; border-radius: 50%;
  background: linear-gradient(135deg, #818cf8, #6366f1);
  color: #fff; display: flex; align-items: center; justify-content: center;
  font-size: 18px; font-weight: 700;
}
.student-name-lg { font-size: 17px; font-weight: 700; color: var(--text-a); }
.student-meta-lg { font-size: 12px; color: var(--text-b); margin-top: 2px; }

/* Recommendation card */
.rec-card { background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px; padding: 18px 22px; margin-bottom: 12px; }
.rec-title { font-size: 13px; font-weight: 600; color: var(--text-a); margin-bottom: 10px; }
.rec-item { display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-radius: 8px; margin-bottom: 3px; font-size: 14px; color: var(--text-a); }
.rec-item.gold { background: rgba(245,158,11,0.12); }
.rec-item.silver { background: rgba(148,163,184,0.08); }
.rec-item.bronze { background: rgba(239,68,68,0.08); }
.rec-medal { font-size: 20px; }
.rec-event { font-weight: 600; }
.rec-score { margin-left: auto; font-weight: 700; color: var(--indigo); }

/* Empty state */
.empty-hint { text-align: center; color: var(--text-c); padding: 32px; font-size: 13px; }

/* Score table */
.score-table-wrap {
  background: var(--bg-card); border: 1px solid var(--border-sub); border-radius: 14px; overflow: hidden;
}
.score-table-wrap :deep(.el-table) { font-size: 12px; background: transparent; }
.score-table-wrap :deep(.el-table th) {
  background: #0f1e35; color: var(--text-b); font-weight: 600; font-size: 11px; padding: 10px 8px; border-bottom-color: var(--border);
}
.score-table-wrap :deep(.el-table td) { padding: 8px; border-bottom-color: var(--border-sub); background: transparent; color: var(--text-a); }
.score-table-wrap :deep(.el-table tr) { background: transparent; }
.score-table-wrap :deep(.el-table--striped .el-table__body tr.el-table__row--striped td) { background: rgba(255,255,255,0.015); }
.score-table-wrap :deep(.el-table__body tr:hover td) { background: var(--bg-hover) !important; }
.cell-score { display: inline-flex; flex-direction: column; align-items: center; line-height: 1.25; font-weight: 600; color: var(--text-a); }
.cell-best { color: var(--emerald); font-weight: 700; }
.cell-date { font-size: 10px; font-weight: 400; color: var(--text-c); font-variant-numeric: tabular-nums; }
.cell-stale { color: var(--amber); font-weight: 700; }
.cell-empty { color: #475569; }
.hint-stale { color: var(--amber); font-weight: 600; }
.table-hint { padding: 8px 16px; font-size: 11px; color: var(--text-c); background: #0f1e35; }

/* Clickable student rows -> personal track */
.matrix-table :deep(.el-table__body tr) { cursor: pointer; }
.stu-link { color: var(--cyan); font-weight: 600; }
.ro-badge { margin-left: 8px; font-size: 11px; font-weight: 400; color: #7d8fb9; border: 1px solid #2c3a55; border-radius: 4px; padding: 1px 6px; }
.matrix-table :deep(.el-table__body tr:hover .stu-link) { text-decoration: underline; }
</style>
