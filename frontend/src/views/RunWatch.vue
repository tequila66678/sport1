<template>
  <div class="rw">
    <!-- 登录 -->
    <div v-if="!authed" class="center">
      <div class="card">
        <h2>⏱ 长跑秒表计时</h2>
        <p class="sub">请用学校管理员账号登录</p>
        <input v-model="user" placeholder="账号" autocomplete="username" />
        <input v-model="pass" type="password" placeholder="密码" autocomplete="current-password" @keyup.enter="login" />
        <button class="big primary" @click="login" :disabled="loggingIn">{{ loggingIn ? '登录中…' : '登录' }}</button>
        <p v-if="loginErr" class="err">{{ loginErr }}</p>
      </div>
    </div>

    <!-- 准备 -->
    <div v-else-if="mode === 'ready'" class="center">
      <div class="card">
        <h2>⏱ {{ schoolName || '长跑秒表计时' }}</h2>

        <label class="lbl">测试班级</label>
        <select v-model.number="classId" class="big-select" @change="onClassChange">
          <option :value="0" disabled>请选择班级…</option>
          <option v-for="c in classList" :key="c.id" :value="c.id">{{ c.name }} · {{ c.total }}人</option>
        </select>
        <p v-if="!classList.length" class="err">名单为空，请点下方「刷新名单」同步</p>

        <label class="lbl">组别（名单按组别过滤）</label>
        <div class="seg">
          <button :class="['seg-btn', 'male', { on: group === 'male' }]" @click="setGroup('male')">
            男子组 · 1000米
          </button>
          <button :class="['seg-btn', 'female', { on: group === 'female' }]" @click="setGroup('female')">
            女子组 · 800米
          </button>
        </div>

        <div class="roster">
          <div class="roster-head">
            本组 <b>{{ groupStudents.length }}</b> 人
            <span class="roster-ev">{{ currentEvent ? currentEvent.name : '未找到对应项目' }}</span>
          </div>
          <div class="chips">
            <span v-for="s in groupStudents" :key="s.id" class="chip">{{ s.name }}</span>
            <span v-if="!groupStudents.length" class="chip-empty">本班该组别无学生</span>
          </div>
        </div>

        <p class="hint">
          每有学生冲线 → 点一次 <b>压线</b> 记下名次与时间 → 点他的名字完成配对。<br />
          两人几乎同时到线：点该名次右侧 <b>＋</b>，就把同一成绩配给多人（同到）。
        </p>

        <button class="big primary" @click="start" :disabled="!canStart">▶ 开始计时</button>
        <button class="ghost" @click="refreshSync">刷新名单</button>
        <p v-if="restoreTip" class="warn">{{ restoreTip }}</p>
      </div>
    </div>

    <!-- 计时中 -->
    <div v-else-if="mode === 'running'" class="live">
      <div class="hud">
        <div class="hud-tag">{{ className }} · {{ groupLabel }}</div>
        <div class="timer">{{ timerText }}</div>
        <div class="hud-sub">
          <template v-if="tapHint">
            <span class="tap-hint">{{ tapHint }}</span>
          </template>
          <template v-else>
            <span class="arrived">名次 {{ laps.length }}</span>
            <span class="paired">已配 {{ pairedCount }} / {{ groupStudents.length }} 人</span>
          </template>
        </div>
      </div>

      <!-- 名次表 -->
      <div ref="lapList" class="laps">
        <div v-for="(l, i) in laps" :key="l.id"
             :class="['lap-row', { unpaired: !lapFull(l), active: targetLap && targetLap.id === l.id, tie: l.slots > 1 }]"
             @click="focusLap(l)">
          <span class="lp-no">{{ rankOf(l) }}</span>
          <span class="lp-time">{{ fmtRun(l.timeMs) }}</span>
          <span v-if="l.slots > 1" class="tie-x">×{{ l.slots }}</span>
          <span class="lp-names">
            <button v-for="s in l.students" :key="s.id" class="name-chip" title="点一下可取消这位学生"
                    @click.stop="unbindStudent(l, s)">{{ s.name }}</button>
            <span v-if="!lapFull(l)" class="need">
              {{ l.students.length ? `还需 ${l.slots - l.students.length} 人` : '待点名' }}
            </span>
          </span>
          <button :class="['lp-plus', { strong: !lapFull(l) }]"
                  title="同到：这一名次再记一人（同一成绩）" @click.stop="addTie(l)">＋</button>
        </div>
        <div v-if="!laps.length" class="lap-empty">等待第一位学生冲线…</div>
      </div>

      <!-- 点名面板 -->
      <div class="picker">
        <div class="picker-head">
          <template v-if="targetLap">
            给 <b>第 {{ rankOf(targetLap) }} 名</b>（{{ fmtRun(targetLap.timeMs) }}）配对
            <span v-if="targetLap.slots > 1" class="tie-tag">
              同到 {{ targetLap.students.length }}/{{ targetLap.slots }}
            </span>
            → 点名字
          </template>
          <template v-else>全部已配对，等下一人冲线</template>
          <span class="picker-left">剩 {{ remainingStudents.length }} 人</span>
        </div>
        <div class="picker-grid">
          <button v-for="s in remainingStudents" :key="s.id" class="pick-btn" @click="bindStudent(s)">
            <span class="pb-name">{{ s.name }}</span>
            <span class="pb-no">{{ s.student_id }}</span>
          </button>
          <div v-if="!remainingStudents.length" class="pick-empty">本组学生已全部配对</div>
        </div>
      </div>

      <div class="dock">
        <button class="tap-btn" @click="tap">⏱ 压 线</button>
        <div class="dock-side">
          <button class="side-btn undo" :disabled="!laps.length" @click="undo">撤销</button>
          <button class="side-btn end" @click="endRun">结束</button>
        </div>
      </div>
    </div>

    <!-- 核对上传 -->
    <div v-else class="center review-wrap">
      <div class="card wide">
        <h2>核对成绩 · {{ className }} {{ groupLabel }}</h2>
        <p class="sub">
          记录 {{ laps.length }} 个名次 · 已配对 {{ pairedCount }} 人
          <span v-if="unpairedLaps.length" class="warn-line">· 还有 {{ unpairedLaps.length }} 个名次未配满</span>
        </p>
        <p class="note">成绩按秒入库（如 3'45），本页计时保留到 0.01 秒。同到的几名学生共用同一成绩。</p>

        <table>
          <thead>
            <tr><th>名次</th><th>成绩</th><th>学生</th><th>同到</th></tr>
          </thead>
          <tbody>
            <tr v-for="(l, i) in laps" :key="l.id" :class="{ 'row-warn': !lapFull(l) }">
              <td class="c">{{ rankOf(l) }}</td>
              <td class="t">{{ fmtRun(l.timeMs) }}</td>
              <td>
                <div v-for="s in l.students" :key="s.id" class="st-line">
                  <span class="name-ok">{{ s.name }}</span>
                  <span v-if="uploadRes[s.id]">
                    <span v-if="uploadRes[s.id].ok" class="ok" :title="'入库成绩 ' + (uploadRes[s.id].raw_value || '')">
                      ✓ {{ uploadRes[s.id].earned_score }}分
                    </span>
                    <span v-else class="err">{{ '✗ ' + (uploadRes[s.id].reason || '失败') }}</span>
                  </span>
                  <button class="mini-x" @click="unbindStudent(l, s)">✕</button>
                </div>
                <select v-if="!lapFull(l)" class="pick-select" @change="bindFromSelect($event, l)">
                  <option value="">补配学生…</option>
                  <option v-for="s in selectableFor(l)" :key="s.id" :value="s.id">{{ s.name }}（{{ s.student_id }}）</option>
                </select>
              </td>
              <td class="c tie-cell">
                <button class="mini" title="这个成绩再多一个人（同到）" @click="addTie(l)">＋</button>
                <button class="mini" title="减少同到名额" :disabled="l.slots <= 1 || l.slots <= l.students.length"
                        @click="shrinkTie(l)">－</button>
                <div v-if="l.slots > 1" class="tie-num">{{ l.students.length }}/{{ l.slots }}</div>
              </td>
            </tr>
          </tbody>
        </table>

        <div class="rv-tools">
          <button v-if="unpairedLaps.length" class="ghost small" @click="fillByRoster">按名单顺序补填</button>
        </div>

        <button class="big primary" @click="upload" :disabled="!pairedCount || uploading">
          {{ uploading ? '上传中…' : pairedCount ? `上传 ${pairedCount} 人成绩` : '（无可上传成绩）' }}
        </button>
        <p v-for="(m, i) in messages" :key="i" :class="m.ok ? 'ok' : 'err'">{{ m.text }}</p>
        <button class="ghost" @click="resetAll">再来一批</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import api from '../api'

const SYNC_KEY = 'run_sync_cache_v1'      // 与 /run 共用同一份名单缓存
const STORE_KEY = 'run_watch_v1'
const CLASS_KEY = 'run_watch_class_v1'
const GROUP_KEY = 'run_watch_group_v1'

const authed = ref(!!localStorage.getItem('admin_token'))
const user = ref(''); const pass = ref(''); const loggingIn = ref(false); const loginErr = ref('')

const schoolName = ref(''); const schoolId = ref(''); const students = ref([]); const events = ref([])
const classId = ref(Number(localStorage.getItem(CLASS_KEY)) || 0)
const group = ref(localStorage.getItem(GROUP_KEY) || 'male')   // male | female
const mode = ref('ready')                                       // ready | running | review
const laps = ref([])                 // [{ id, timeMs, student: {id,name,student_id}|null }]
const timerText = ref('00:00.00')
const tapHint = ref('')
const restoreTip = ref('')
const messages = ref([]); const uploading = ref(false)
const uploadRes = ref({})

const lapList = ref(null)
let manualTargetId = ref(null)
let startMs = 0, rafId = 0, running = false, wakeLock = null, lapSeq = 0
let hintTimer = null, lastTapAt = 0

/* ---------------- 名单 ---------------- */

const classList = computed(() => {
  const m = new Map()
  for (const s of students.value) {
    if (s.class_id == null) continue
    let c = m.get(s.class_id)
    if (!c) {
      c = { id: s.class_id, name: classLabel(s), total: 0 }
      m.set(s.class_id, c)
    }
    c.total++
  }
  return [...m.values()].sort((a, b) => a.name.localeCompare(b.name, 'zh'))
})

function classLabel(s) {
  return `${s.class_grade || ''}${s.class_name || ''}` || `班级${s.class_id}`
}

const className = computed(() => {
  const c = classList.value.find(x => x.id === classId.value)
  return c ? c.name : ''
})

const groupLabel = computed(() => (group.value === 'male' ? '男子组 1000米' : '女子组 800米'))

// 组别 = 性别：本班 + 本组 → 名单（默认就按组别过滤，不混入另一性别）
const groupStudents = computed(() => {
  const g = group.value === 'male' ? 'M' : 'F'
  return students.value
    .filter(s => s.class_id === classId.value && s.gender === g)
    .sort((a, b) => String(a.student_id).localeCompare(String(b.student_id), 'zh', { numeric: true }))
})

const currentEvent = computed(() => {
  const g = group.value === 'male' ? 'M' : 'F'
  const want = group.value === 'male' ? '1000' : '800'
  let ev = events.value.find(e => (e.gender === g || e.gender === 'both') && String(e.name).includes(want))
  if (!ev) ev = events.value.find(e => e.gender === g)
  return ev || null
})

const canStart = computed(() => !!classId.value && groupStudents.value.length > 0 && !!currentEvent.value)

/* ---------------- 计时 ---------------- */

function fmtRun(ms) {
  const t = Math.max(0, Math.round(ms || 0))
  const m = Math.floor(t / 60000)
  const s = Math.floor((t % 60000) / 1000)
  const cs = Math.floor((t % 1000) / 10)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${String(cs).padStart(2, '0')}`
}

function tick() {
  if (!running) return
  timerText.value = fmtRun(performance.now() - startMs)
  rafId = requestAnimationFrame(tick)
}

function tap() {
  if (!running) return
  const now = performance.now()
  if (now - lastTapAt < 120) return          // 防抖：手抖连点不算两人
  lastTapAt = now
  manualTargetId.value = null                // 新名次出现 → 目标回到最早的未配对
  const timeMs = Math.round(now - startMs)
  const lap = { id: ++lapSeq, timeMs, students: [], slots: 1 }
  laps.value.push(lap)
  showHint(`✓ 第 ${rankOf(lap)} 名 · ${fmtRun(timeMs)}`)
  if (navigator.vibrate) { try { navigator.vibrate(25) } catch (e) {} }
  scrollLapsToBottom()
  saveState()
}

function showHint(text) {
  tapHint.value = text
  if (hintTimer) clearTimeout(hintTimer)
  hintTimer = setTimeout(() => { tapHint.value = ''; hintTimer = null }, 1600)
}

function scrollLapsToBottom() {
  nextTick(() => {
    const el = lapList.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function undo() {
  const last = laps.value.pop()
  if (last) manualTargetId.value = null
  saveState()
}

/* ---------------- 配对 ---------------- */

// 一个名次可挂多人：slots = 该名次应记几人（同到时 >1），students = 实际配到的人
function lapFull(l) { return l.students.length >= l.slots }

const pairedCount = computed(() => laps.value.reduce((n, l) => n + l.students.length, 0))
const unpairedLaps = computed(() => laps.value.filter(l => !lapFull(l)))

// 名次按「占几个位次」累计：三人同到第 1 名 → 下一批是第 4 名（并列后跳号）
function rankOf(l) {
  let n = 1
  for (const x of laps.value) {
    if (x.id === l.id) return n
    n += Math.max(x.slots, 1)
  }
  return n
}

// 配对目标：优先「手动点选的名次」（还没配满时），否则最早一个没配满的名次（按到达顺序补）
const targetLap = computed(() => {
  const mt = manualTargetId.value
  if (mt) {
    const l = laps.value.find(x => x.id === mt)
    if (l && !lapFull(l)) return l
  }
  return laps.value.find(l => !lapFull(l)) || null
})

const boundIds = computed(() => new Set(laps.value.flatMap(l => l.students.map(s => s.id))))

const remainingStudents = computed(() => groupStudents.value.filter(s => !boundIds.value.has(s.id)))

function focusLap(l) {
  if (!lapFull(l)) manualTargetId.value = l.id
}

function bindStudent(s) {
  const l = targetLap.value
  if (!l) return
  if (boundIds.value.has(s.id)) return
  l.students.push({ id: s.id, name: s.name, student_id: s.student_id })
  if (lapFull(l)) manualTargetId.value = null
  saveState()
}

function unbindStudent(l, s) {
  const i = l.students.findIndex(x => x.id === s.id)
  if (i < 0) return
  l.students.splice(i, 1)
  uploadRes.value = {}
  manualTargetId.value = l.id       // 空出一位 → 立刻成为配对目标，方便补人
  saveState()
}

// 同到：这个名次再记一人，成绩与他人完全相同（同一 timeMs）
function addTie(l) {
  if (l.slots >= 10) return
  l.slots++
  saveState()
}

function shrinkTie(l) {
  if (l.slots <= 1 || l.slots <= l.students.length) return
  l.slots--
  saveState()
}

function selectableFor(l) {
  return groupStudents.value.filter(s => !boundIds.value.has(s.id))
}

function bindFromSelect(e, l) {
  const id = Number(e.target.value)
  const s = groupStudents.value.find(x => x.id === id)
  if (!s) return
  l.students.push({ id: s.id, name: s.name, student_id: s.student_id })
  e.target.value = ''
  uploadRes.value = {}
  saveState()
}

// 核对页兜底：把名次空位按名单顺序一次填满（现场漏点名字时用，需确认）
function fillByRoster() {
  const rest = unpairedLaps.value
  const cand = remainingStudents.value
  if (!rest.length || !cand.length) return
  const need = rest.reduce((n, l) => n + (l.slots - l.students.length), 0)
  const n = Math.min(need, cand.length)
  if (!confirm(`将把 ${n} 个空位按名单顺序依次填入：\n${cand.slice(0, n).map(s => s.name).join('、')}\n\n仅在确认名次顺序与名单顺序一致时使用。`)) return
  let k = 0
  for (const l of rest) {
    while (l.students.length < l.slots && k < n) {
      const s = cand[k++]
      l.students.push({ id: s.id, name: s.name, student_id: s.student_id })
    }
  }
  uploadRes.value = {}
  saveState()
}

/* ---------------- 流程 ---------------- */

async function login() {
  loginErr.value = ''
  loggingIn.value = true
  try {
    const res = await api.post('/auth/login', { username: user.value, password: pass.value })
    localStorage.setItem('admin_token', res.data.access_token)
    if (res.data.refresh_token) localStorage.setItem('admin_refresh', res.data.refresh_token)
    localStorage.setItem('admin_info', JSON.stringify(res.data.admin))
    authed.value = true
    await refreshSync()
    restoreState()
  } catch (e) {
    loginErr.value = '登录失败，请检查账号密码'
  }
  loggingIn.value = false
}

async function refreshSync() {
  try {
    const res = await api.get('/device/sync')
    localStorage.setItem(SYNC_KEY, JSON.stringify(res.data))
    applySync(res.data)
  } catch (e) {
    const cache = localStorage.getItem(SYNC_KEY)
    if (cache) applySync(JSON.parse(cache))
    else alert('无法同步学生名单，请检查网络与账号')
  }
}

function applySync(data) {
  schoolName.value = data.school_name || ''
  schoolId.value = data.school_id || ''
  events.value = data.long_run_events || []
  students.value = data.students || []
  if (classId.value && !students.value.some(s => s.class_id === classId.value)) {
    classId.value = 0
    try { localStorage.removeItem(CLASS_KEY) } catch (e) {}
  }
}

function onClassChange() {
  try { localStorage.setItem(CLASS_KEY, String(classId.value)) } catch (e) {}
}

function setGroup(g) {
  group.value = g
  try { localStorage.setItem(GROUP_KEY, g) } catch (e) {}
}

function start() {
  if (!canStart.value) {
    alert(!currentEvent.value ? '本校区没有 800/1000 米项目，请先在项目设置里创建' : '请先选班级')
    return
  }
  running = true
  laps.value = []; lapSeq = 0
  manualTargetId.value = null
  messages.value = []; uploadRes.value = {}
  startMs = performance.now()
  mode.value = 'running'
  timerText.value = '00:00.00'
  saveState()
  tick()
  requestWakeLock()
}

async function requestWakeLock() {
  try { if (navigator.wakeLock) wakeLock = await navigator.wakeLock.request('screen') } catch (e) {}
}

function endRun() {
  if (!running) return
  running = false
  cancelAnimationFrame(rafId)
  if (wakeLock) { try { wakeLock.release() } catch (e) {} wakeLock = null }
  mode.value = 'review'
  saveState()
}

function resetAll() {
  running = false
  cancelAnimationFrame(rafId)
  laps.value = []; lapSeq = 0
  manualTargetId.value = null
  messages.value = []; uploadRes.value = {}; restoreTip.value = ''
  try { localStorage.removeItem(STORE_KEY) } catch (e) {}
  mode.value = 'ready'
}

/* ---------------- 上传 ---------------- */

async function upload() {
  if (!pairedCount.value || uploading.value) return
  if (!currentEvent.value) {
    messages.value = [{ ok: false, text: '本组别对应的项目不存在（可能已被删除），请重新选择后上传' }]
    return
  }
  // 同到：同一名次的多名学生共用这个 timeMs，各提交一条
  const rows = []
  for (const l of laps.value) for (const s of l.students) rows.push({ sid: s.id, name: s.name, time_ms: l.timeMs })
  uploading.value = true; messages.value = []
  try {
    const res = await api.post('/device/scores', {
      event_id: currentEvent.value.id,
      scores: rows.map(r => ({ student_id: r.sid, time_ms: r.time_ms })),
    })
    const bySid = {}
    res.data.forEach(i => { bySid[i.student_id] = i })
    uploadRes.value = bySid
    const failed = rows.filter(r => {
      const x = bySid[r.sid]
      return !x || !x.ok
    })
    if (!failed.length) {
      messages.value.push({ ok: true, text: `✅ ${rows.length} 人成绩已全部上传` })
      try { localStorage.removeItem(STORE_KEY) } catch (e) {}
    } else {
      for (const r of failed) {
        const x = bySid[r.sid]
        messages.value.push({ ok: false, text: `${r.name} 上传失败：${x ? (x.reason || '未知原因') : '服务端未确认'}` })
      }
      messages.value.push({ ok: true, text: `成功 ${rows.length - failed.length} 人，其余可改后重传` })
      saveState()
    }
  } catch (e) {
    const st = e && e.response ? e.response.status : 0
    if (st === 401) {
      messages.value.push({ ok: false, text: '登录已过期，请重新登录后上传（本批已保存在本机）' })
      authed.value = false
    } else if (st === 404) {
      messages.value.push({ ok: false, text: '项目不存在或已失效，请重新选择班级与组别' })
    } else {
      messages.value.push({ ok: false, text: `上传失败（${st || '网络错误'}），本批已保存在本机，可稍后重试` })
      saveState()
    }
  }
  uploading.value = false
}

/* ---------------- 本机留存 ---------------- */

function saveState() {
  if (!laps.value.length) return
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      schoolId: schoolId.value, classId: classId.value, group: group.value, laps: laps.value,
    }))
  } catch (e) {}
}

function restoreState() {
  const raw = localStorage.getItem(STORE_KEY)
  if (!raw) return
  try {
    const st = JSON.parse(raw)
    if (!st || !Array.isArray(st.laps) || !st.laps.length) return
    if (st.schoolId && schoolId.value && st.schoolId !== schoolId.value) return
    // 兼容上一版存档（单人：student 字段）→ 统一成 students 数组 + slots
    laps.value = st.laps.map(l => {
      const studs = Array.isArray(l.students) ? l.students : (l.student ? [l.student] : [])
      return {
        id: ++lapSeq,
        timeMs: l.timeMs,
        students: studs,
        slots: Math.max(1, Number(l.slots) || 1, studs.length),
      }
    })
    if (st.classId) classId.value = st.classId
    if (st.group) group.value = st.group
    mode.value = 'review'
    restoreTip.value = `已恢复上次未上传的 ${st.laps.length} 个名次（秒表已停，请核对后上传或点“再来一批”）`
    messages.value.push({ ok: false, text: restoreTip.value })
  } catch (e) {}
}

/* ---------------- 键盘 / 生命周期 ---------------- */

function onKey(e) {
  if (mode.value !== 'running') return
  if (e.code === 'Space' || e.code === 'Enter') {
    e.preventDefault()
    tap()
  } else if (e.code === 'Backspace') {
    e.preventDefault()
    undo()
  }
}

onMounted(async () => {
  window.addEventListener('keydown', onKey)
  if (authed.value) { await refreshSync(); restoreState() }
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  running = false
  cancelAnimationFrame(rafId)
  if (wakeLock) { try { wakeLock.release() } catch (e) {} }
})
</script>

<style scoped>
.rw { min-height: 100vh; background: #020817; color: #eee; font-family: "Microsoft YaHei", system-ui, sans-serif; }

.center { min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 14px; box-sizing: border-box; }
.review-wrap { align-items: flex-start; padding-top: 16px; }
.card { background: #0f172a; border: 1px solid #1e293b; border-radius: 18px; padding: 24px 18px; width: 100%; max-width: 480px; text-align: center; box-sizing: border-box; }
.card.wide { max-width: 720px; }
.card h2 { margin: 0 0 10px; font-size: clamp(19px, 5.2vw, 26px); }
.sub { color: #94a3b8; margin: 0 0 16px; font-size: clamp(12px, 3.4vw, 15px); }
.note { color: #64748b; font-size: 12px; margin: -10px 0 8px; }
.hint { color: #cbd5e1; font-size: clamp(12px, 3.4vw, 15px); margin: 4px 0 16px; line-height: 1.7; }
.hint b { color: #4ade80; }
.lbl { display: block; text-align: left; color: #94a3b8; font-size: clamp(12px, 3.4vw, 14px); margin: 14px 2px 4px; }
input { display: block; width: 100%; box-sizing: border-box; margin: 10px 0; padding: clamp(11px, 3.4vw, 15px); font-size: clamp(16px, 4.4vw, 19px); border-radius: 10px; border: 1px solid #334155; background: #1e293b; color: #eee; }
select { font-family: inherit; }
.big-select { display: block; width: 100%; margin: 0; padding: clamp(12px, 3.6vw, 15px); font-size: clamp(15px, 4.2vw, 18px); border-radius: 10px; background: #1e293b; color: #eee; border: 1px solid #334155; }
button { margin: 6px 2px; padding: clamp(11px, 3.4vw, 15px) clamp(14px, 4.6vw, 22px); font-size: clamp(15px, 4vw, 18px); border: none; border-radius: 12px; cursor: pointer; color: #fff; touch-action: manipulation; font-family: inherit; }
.big.primary { background: #16a34a; font-size: clamp(18px, 5.2vw, 24px); padding: clamp(13px, 3.8vw, 17px) clamp(22px, 7vw, 36px); }
.ghost { background: #475569; }
.ghost.small { font-size: 13px; padding: 8px 12px; }
button:disabled { opacity: .4; }
.err { color: #f87171; font-size: clamp(12px, 3.4vw, 15px); }
.ok { color: #4ade80; font-size: clamp(12px, 3.4vw, 15px); }
.warn { color: #fbbf24; font-size: clamp(12px, 3.4vw, 14px); margin-top: 8px; }
.warn-line { color: #fbbf24; }

/* 组别切换 */
.seg { display: flex; gap: 8px; margin-bottom: 12px; }
.seg-btn { flex: 1; margin: 0; padding: clamp(12px, 3.4vw, 15px) 6px; font-size: clamp(14px, 3.8vw, 17px); background: #1e293b; border: 1px solid #334155; color: #94a3b8; border-radius: 12px; }
.seg-btn.male.on { background: rgba(96,165,250,.16); border-color: #60a5fa; color: #93c5fd; box-shadow: 0 0 0 1px rgba(96,165,250,.35) inset; }
.seg-btn.female.on { background: rgba(244,114,182,.16); border-color: #f472b6; color: #f9a8d4; box-shadow: 0 0 0 1px rgba(244,114,182,.35) inset; }

/* 名单预览 */
.roster { background: #0b1326; border: 1px solid #1e293b; border-radius: 12px; padding: 10px; margin-bottom: 12px; text-align: left; }
.roster-head { color: #cbd5e1; font-size: clamp(12px, 3.4vw, 14px); margin-bottom: 8px; }
.roster-head b { color: #4ade80; }
.roster-ev { color: #64748b; margin-left: 6px; }
.chips { display: flex; flex-wrap: wrap; gap: 5px; max-height: 132px; overflow-y: auto; -webkit-mask-image: linear-gradient(to bottom, #000 88%, transparent); mask-image: linear-gradient(to bottom, #000 88%, transparent); }
.chip { background: #1e293b; border: 1px solid #334155; border-radius: 7px; padding: 3px 8px; font-size: clamp(12px, 3.2vw, 14px); color: #cbd5e1; }
.chip-empty { color: #475569; font-size: 13px; }

/* ===== 计时中 ===== */
.live { height: 100vh; height: 100dvh; display: flex; flex-direction: column; overflow: hidden; box-sizing: border-box; padding: 6px 8px calc(6px + env(safe-area-inset-bottom)); gap: 6px; }
.hud { flex: none; text-align: center; position: relative; }
.hud-tag { color: #64748b; font-size: clamp(11px, 3vw, 13px); }
/* 秒表宽度自适应：8 个字符在 400px 竖屏也要放得下，取 vw / vh 的较小值 */
.timer { font-size: clamp(38px, min(16vw, 11vh), 100px); font-weight: 800; font-variant-numeric: tabular-nums; color: #4ade80; line-height: 1.04; letter-spacing: .5px; white-space: nowrap; text-shadow: 0 0 22px rgba(74,222,128,.25); }
.hud-sub { display: flex; justify-content: center; align-items: baseline; gap: 10px; font-size: clamp(11px, 3vw, 14px); color: #94a3b8; min-height: 18px; }
.hud-sub .arrived { color: #facc15; font-weight: 700; }
.hud-sub .paired { color: #60a5fa; }
/* 压线反馈跟状态同一行，不遮挡秒表大数字 */
.tap-hint { color: #4ade80; font-weight: 700; font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.laps { flex: none; max-height: 30vh; overflow-y: auto; display: flex; flex-direction: column; gap: 3px; }
.lap-row { flex: none; display: flex; align-items: center; gap: 7px; padding: 4px 8px 4px 10px; min-height: clamp(32px, 5vh, 42px); background: #0f172a; border-radius: 8px; border: 1px solid transparent; font-size: clamp(14px, 3.8vw, 17px); }
.lap-row.unpaired { border-left: 3px solid #facc15; background: rgba(250,204,21,.05); }
.lap-row.active { border: 1px solid #facc15; background: rgba(250,204,21,.14); box-shadow: 0 0 0 1px rgba(250,204,21,.55) inset; }
.lap-row.tie { border-left-color: #38bdf8; }
.lp-no { width: 24px; color: #64748b; text-align: center; flex: none; font-variant-numeric: tabular-nums; }
.lp-time { flex: none; font-variant-numeric: tabular-nums; font-weight: 700; color: #4ade80; }
/* 同到标记：这一名次记了几人（共用同一成绩） */
.tie-x { flex: none; color: #7dd3fc; font-size: .8em; font-weight: 700; font-variant-numeric: tabular-nums; }
/* 一个名次可挂多人：名字做成可点的 chip，点一下即取消这位 */
.lp-names { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 3px; }
.name-chip { margin: 0; padding: 1px 7px; font-size: inherit; font-weight: 600; border-radius: 6px; background: #1e293b; border: 1px solid #334155; color: #e2e8f0; }
.name-chip:active { background: #7f1d1d; border-color: #b91c1c; }
.need { color: #facc15; font-size: clamp(12px, 3.2vw, 14px); }
.lp-plus { flex: none; margin: 0; padding: 0; width: clamp(26px, 7vw, 32px); height: clamp(24px, 6vw, 30px); font-size: clamp(14px, 4vw, 18px); line-height: 1; border-radius: 7px; background: #1e293b; border: 1px solid #3f4d63; color: #8fa3c0; }
/* 未配满时按钮亮起来，提示"这一名次还能再加一人" */
.lp-plus.strong { background: #1e3a8a; border-color: #3b82f6; color: #bfdbfe; }
.lap-empty { color: #475569; font-size: clamp(13px, 3.4vw, 15px); text-align: center; padding: 10px; }

.picker { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 5px; background: #0f172a; border: 1px solid #1e293b; border-radius: 12px; padding: 6px 7px; }
.picker-head { flex: none; color: #cbd5e1; font-size: clamp(12px, 3.4vw, 14px); display: flex; justify-content: space-between; gap: 8px; }
.picker-head b { color: #facc15; }
.tie-tag { color: #7dd3fc; background: rgba(56,189,248,.12); border: 1px solid rgba(56,189,248,.35); border-radius: 5px; padding: 0 5px; font-size: .92em; }
.picker-left { color: #64748b; flex: none; }
.picker-grid { flex: 1; min-height: 0; overflow-y: auto; display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; align-content: start; }
.pick-btn { margin: 0; display: flex; flex-direction: column; align-items: center; gap: 1px; padding: 8px 2px; border-radius: 10px; background: #1e293b; border: 1px solid #334155; color: #e2e8f0; }
.pick-btn:active { background: #16a34a; border-color: #22c55e; }
.pb-name { font-size: clamp(15px, 4vw, 18px); font-weight: 700; }
.pb-no { font-size: 11px; color: #64748b; font-variant-numeric: tabular-nums; }
.pick-empty { grid-column: 1 / -1; color: #475569; font-size: 14px; text-align: center; padding: 12px; }

.dock { flex: none; display: flex; gap: 8px; align-items: stretch; }
.tap-btn { flex: 1; margin: 0; height: clamp(70px, 11vh, 100px); border-radius: 16px; background: linear-gradient(180deg, #22c55e, #15803d); font-size: clamp(22px, 6.4vw, 32px); font-weight: 800; letter-spacing: 3px; box-shadow: 0 6px 18px rgba(22,163,74,.28); }
.tap-btn:active { filter: brightness(1.15); }
.dock-side { width: 22%; max-width: 118px; display: flex; flex-direction: column; gap: 6px; }
.side-btn { margin: 0; flex: 1; padding: 0 4px; border-radius: 12px; font-size: clamp(13px, 3.6vw, 16px); white-space: nowrap; line-height: 1.1; }
.side-btn.undo { background: #334155; color: #cbd5e1; }
.side-btn.end { background: #b91c1c; }

/* ===== 核对 ===== */
table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: clamp(13px, 3.4vw, 16px); }
th, td { border: 1px solid #1e293b; padding: clamp(5px, 1.5vw, 8px) 5px; text-align: left; }
th { background: #1e293b; text-align: center; color: #94a3b8; font-weight: 600; font-size: 13px; }
td.c { text-align: center; }
td.t { font-variant-numeric: tabular-nums; font-weight: 700; color: #4ade80; white-space: nowrap; }
.row-warn td { background: rgba(250,204,21,.06); }
.name-ok { color: #e2e8f0; font-weight: 600; }
.pick-select { width: 100%; padding: 5px 4px; font-size: clamp(13px, 3.4vw, 15px); border-radius: 7px; background: #1e293b; color: #eee; border: 1px solid #334155; }
.mini { margin: 0; padding: 3px 9px; font-size: 12px; background: #334155; border-radius: 6px; }
.mini-x { margin: 0 0 0 4px; padding: 1px 5px; font-size: 11px; background: #334155; border-radius: 5px; color: #94a3b8; }
.st-line { display: flex; align-items: center; gap: 6px; padding: 1px 0; }
.tie-cell { white-space: nowrap; }
.tie-cell .mini { display: inline-block; margin: 0 2px; padding: 2px 7px; }
.tie-num { color: #7dd3fc; font-size: 11px; font-variant-numeric: tabular-nums; }
.rv-tools { text-align: left; margin: 2px 0 8px; }
</style>
