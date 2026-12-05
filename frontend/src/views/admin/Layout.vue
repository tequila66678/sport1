<template>
  <div class="app-shell">
    <!-- Semi-transparent overlay -->
    <transition name="fade">
      <div v-if="drawerOpen" class="drawer-overlay" @click="drawerOpen = false" />
    </transition>

    <!-- Slide-out semi-transparent drawer -->
    <transition name="slide">
      <div v-if="drawerOpen" class="nav-drawer">
        <div class="drawer-header">
          <span class="drawer-title">导航菜单</span>
          <el-button text circle @click="drawerOpen = false">
            <el-icon :size="18"><Close /></el-icon>
          </el-button>
        </div>
        <div class="drawer-menu">
          <div
            v-for="item in navItems"
            :key="item.path"
            class="drawer-item"
            :class="{ active: route.path === item.path }"
            @click="navTo(item.path)"
          >
            <el-icon :size="18"><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </div>
        </div>
      </div>
    </transition>

    <!-- Main content area -->
    <div class="main-area">
      <!-- Topbar -->
      <header class="topbar">
        <div class="topbar-left">
          <!-- Nav trigger button -->
          <el-button class="nav-trigger" @click="drawerOpen = !drawerOpen">
            导航
          </el-button>
          <!-- Brand -->
          <span class="topbar-brand">🏫 体育成绩管理系统</span>
        </div>

        <div class="topbar-right">
          <span class="current-school">🏫 {{ schoolName }}</span>
          <span class="role-badge" :class="adminInfo?.role">{{ roleLabel }}</span>
          <el-select
            v-if="adminInfo?.role === 'super'"
            v-model="currentSchoolId"
            size="small"
            class="school-switch"
            @change="switchSchool"
            placeholder="切换学校"
          >
            <el-option :value="null" label="全部学校" />
            <el-option v-for="s in schools" :key="s.id" :value="s.id" :label="s.name" />
          </el-select>
          <span class="user-avatar">{{ avatarChar }}</span>
          <span class="user-name">{{ adminInfo?.display_name || '管理员' }}</span>
          <el-button type="danger" text size="small" @click="logout">退出</el-button>
        </div>
      </header>

      <!-- Page content -->
      <main class="main-content">
        <!-- 只缓存成绩录入页：跨页去看「个人追踪」返回时能原样续录；其余页不缓存，保持每次进入都刷新 -->
        <router-view v-slot="{ Component }">
          <keep-alive :include="['ScoreEntry']">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </main>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  Close, DataAnalysis, EditPen, User, TrendCharts, Setting, Calendar, Flag
} from '@element-plus/icons-vue'
import api, { persistLogin, clearLogin } from '../../api'

const router = useRouter()
const route = useRoute()
const adminInfo = ref(null)
const schoolName = ref('')
const drawerOpen = ref(false)
const schools = ref([])
const currentSchoolId = ref(null)

const navItems = [
  { label: '驾驶舱',   path: '/admin/dashboard',   icon: DataAnalysis },
  { label: '成绩录入', path: '/admin/score-entry',  icon: EditPen },
  { label: '统计分析', path: '/admin/statistics',   icon: TrendCharts },
  { label: '学生管理', path: '/admin/students',     icon: User },
  { label: '出勤统计', path: '/admin/attendance',   icon: Calendar },
  { label: '项目测试', path: '/admin/devices',      icon: Flag },
  { label: '系统设置', path: '/admin/settings',     icon: Setting, role: '!teacher' },
]

const avatarChar = computed(() => (adminInfo.value?.display_name || '管')[0])

const roleLabel = computed(() => {
  const map = { super: '超级管理员', admin: '学校管理员', teacher: '教师' }
  return map[adminInfo.value?.role] || '管理员'
})

function navTo(path) {
  drawerOpen.value = false
  router.push(path)
}

onMounted(async () => {
  const info = localStorage.getItem('admin_info')
  if (info) {
    adminInfo.value = JSON.parse(info)
    currentSchoolId.value = adminInfo.value.school_id
  }
  try {
    const res = await api.get('/config/public')
    schoolName.value = res.data.school_name || '体育成绩管理系统'
  } catch {}
  if (adminInfo.value?.role === 'super') {
    try {
      const res = await api.get('/schools')
      schools.value = res.data
    } catch {}
  }
})

async function switchSchool(schoolId) {
  try {
    const res = await api.post('/auth/switch-school', { school_id: schoolId })
    persistLogin(res.data)
    adminInfo.value = res.data.admin
    currentSchoolId.value = schoolId
    schoolName.value = res.data.admin.school_name || '全部学校'
    location.reload()
  } catch {
    location.reload()
  }
}

function logout() {
  clearLogin()
  router.push('/admin/login')
}
</script>

<style scoped>
/* ========== Shell ========== */
.app-shell {
  display: flex;
  min-height: 100vh;
  position: relative;
  overflow: hidden;
}

/* ========== Drawer overlay ========== */
.drawer-overlay {
  position: fixed; inset: 0;
  background: rgba(0, 0, 0, 0.25);
  z-index: 998;
}

/* ========== Drawer panel ========== */
.nav-drawer {
  position: fixed; top: 0; left: 0; bottom: 0;
  width: 260px;
  background: rgba(24, 40, 65, 0.96);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  z-index: 999;
  display: flex; flex-direction: column;
  box-shadow: 4px 0 24px rgba(0, 0, 0, 0.4);
  border-right: 1px solid rgba(255, 255, 255, 0.06);
}

.drawer-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 16px 16px 12px 20px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.drawer-title {
  color: rgba(255, 255, 255, 0.7);
  font-size: 13px; letter-spacing: 1px;
}

.drawer-menu {
  flex: 1; padding: 8px;
  display: flex; flex-direction: column; gap: 2px;
}

.drawer-item {
  display: flex; align-items: center; gap: 12px;
  padding: 12px 16px; border-radius: 8px;
  color: rgba(255, 255, 255, 0.75);
  font-size: 14.5px; cursor: pointer;
  transition: all 0.15s; user-select: none;
}
.drawer-item:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #fff;
}
.drawer-item.active {
  background: rgba(64, 158, 255, 0.2);
  color: #60a5fa;
}

/* ========== Transitions ========== */
.fade-enter-active, .fade-leave-active {
  transition: opacity 0.25s ease;
}
.fade-enter-from, .fade-leave-to {
  opacity: 0;
}

.slide-enter-active, .slide-leave-active {
  transition: transform 0.28s cubic-bezier(0.22, 0.61, 0.36, 1);
}
.slide-enter-from, .slide-leave-to {
  transform: translateX(-100%);
}

/* ========== Main area ========== */
.main-area {
  flex: 1; display: flex; flex-direction: column;
  min-width: 0;
}

/* ========== Topbar ========== */
.topbar {
  background: #fff; border-bottom: 1px solid #e8e6e1;
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 16px; height: 50px; gap: 12px;
  flex-shrink: 0;
  /* Reset Element Plus dark variables for the light topbar */
  --el-input-text-color: #303133;
  --el-input-bg-color: #fff;
  --el-text-color-regular: #303133;
  --el-fill-color-blank: #fff;
  --el-border-color: #dcdfe6;
}
.topbar-left { display: flex; align-items: center; gap: 4px; min-width: 0; }
.topbar-right { display: flex; align-items: center; gap: 12px; flex-shrink: 0; }

/* Nav trigger button */
.nav-trigger {
  padding: 5px 14px; font-size: 13px; letter-spacing: 1px;
}

/* Brand */
.topbar-brand {
  font-size: 15px; font-weight: 700; color: #303133;
  white-space: nowrap; user-select: none;
  /* 窄屏时允许收缩并省略，避免把顶栏撑出视口 */
  min-width: 0; overflow: hidden; text-overflow: ellipsis;
}

/* Current school */
.current-school {
  font-size: 12.5px; color: #525252; font-weight: 500;
  max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}

/* Role badge */
.role-badge {
  font-size: 10px; font-weight: 700; letter-spacing: 0.5px;
  padding: 2px 8px; border-radius: 10px; white-space: nowrap;
}
.role-badge.super  { background: #fef3c7; color: #92400e; }
.role-badge.admin  { background: #dbeafe; color: #1e40af; }
.role-badge.teacher { background: #f3f4f6; color: #6b7280; }

/* School switcher */
.school-switch { width: 140px; }

/* User area */
.user-avatar {
  width: 28px; height: 28px; border-radius: 50%;
  background: #4f46e5; color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-size: 12px; font-weight: 700; flex-shrink: 0;
}
.user-name {
  font-size: 13px; color: #303133; font-weight: 500;
  max-width: 100px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}

/* ========== Main content ========== */
.main-content {
  padding: 12px; background: #020817;
  flex: 1; min-height: 0;
}

@media (max-width: 767px) {
  .main-content { padding: 8px; }
  .current-school { display: none; }
  .role-badge { display: none; }
  .nav-drawer { width: 240px; }
  /* 顶栏在窄屏收紧：隐藏用户名、品牌省略，保证「退出」按钮不被挤出屏幕 */
  .user-name { display: none; }
  .topbar { padding: 0 10px; gap: 8px; }
  .topbar-right { gap: 8px; }
  .school-switch { width: 112px; }
}

@media (max-width: 420px) {
  /* 超窄屏再让品牌整体让位，只留导航按钮 + 右侧操作区 */
  .topbar-brand { display: none; }
  .school-switch { width: 96px; }
}
</style>

<!-- Global overrides for teleported Element Plus components (rendered to body, unscoped) -->
<style>
/* ===== INPUT TEXT COLOR (most critical — invisible text fix) ===== */
.el-input__inner {
  color: #e0e8f8 !important;
  background-color: rgba(255,255,255,0.04) !important;
}
.el-input__inner::placeholder {
  color: #64748b !important;
}
.el-input__inner:focus {
  color: #fff !important;
}

.el-textarea__inner {
  color: #e0e8f8 !important;
  background-color: rgba(255,255,255,0.04) !important;
}
.el-textarea__inner::placeholder {
  color: #64748b !important;
}

/* Form labels */
.el-form-item__label {
  color: #8ea0c8 !important;
}

/* Select dropdown */
.el-select-dropdown {
  background: #0f1e3d !important;
  border: 1px solid rgba(100,120,255,0.25) !important;
}
.el-select-dropdown__item {
  color: #c0d0f0 !important;
}
.el-select-dropdown__item.hover,
.el-select-dropdown__item:hover {
  background: rgba(100,120,255,0.15) !important;
}
.el-select-dropdown__item.selected {
  color: #a0b8ff !important;
  font-weight: 600;
}

/* Date picker panel */
.el-picker-panel {
  background: #0f1e3d !important;
  border: 1px solid rgba(100,120,255,0.25) !important;
  color: #c0d0f0 !important;
}
.el-date-picker__header-label {
  color: #c0d0f0 !important;
}
.el-date-table th {
  color: #7d8fb9 !important;
}
.el-date-table td {
  color: #c0d0f0 !important;
}
.el-date-table td.current:not(.disabled) .el-date-table-cell__text {
  background: rgba(88,101,255,0.3) !important;
  color: #fff !important;
}
.el-date-table td:hover:not(.disabled) .el-date-table-cell__text {
  background: rgba(100,120,255,0.15) !important;
}
.el-picker-panel__icon-btn {
  color: #8ea0c8 !important;
}
.el-picker-panel__icon-btn:hover {
  color: #a0b8ff !important;
}

/* Dialog (teleported) */
.el-overlay {
  background: rgba(0,0,0,0.5) !important;
}
.el-dialog {
  background: rgba(12,26,61,0.95) !important;
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border: 1px solid rgba(100,120,255,0.2) !important;
  border-radius: 20px !important;
}
.el-dialog__title {
  color: #fff !important;
}
.el-dialog__body {
  color: #c0d0f0 !important;
}

/* Message box */
.el-message-box {
  background: #0f1e3d !important;
  border: 1px solid rgba(100,120,255,0.2) !important;
}
.el-message-box__title {
  color: #fff !important;
}
.el-message-box__message {
  color: #c0d0f0 !important;
}

/* Input autofill override */
.el-input__inner:-webkit-autofill,
.el-input__inner:-webkit-autofill:hover,
.el-input__inner:-webkit-autofill:focus {
  -webkit-text-fill-color: #fff !important;
  -webkit-box-shadow: 0 0 0px 1000px #0f1e35 inset !important;
  transition: background-color 5000s ease-in-out 0s;
}

/* Popper / tooltip */
.el-popper {
  background: #0f1e3d !important;
  border: 1px solid rgba(100,120,255,0.2) !important;
  color: #c0d0f0 !important;
}
.el-popper__arrow::before {
  background: #0f1e3d !important;
  border: 1px solid rgba(100,120,255,0.2) !important;
}

/* Time picker panel */
.el-time-panel {
  background: #0f1e3d !important;
  border-left: 1px solid rgba(100,120,255,0.2) !important;
}
.el-time-spinner__item {
  color: #7d8fb9 !important;
}
.el-time-spinner__item.active:not(.disabled) {
  color: #a0b8ff !important;
}

/* Input number */
.el-input-number__decrease,
.el-input-number__increase {
  background: rgba(255,255,255,0.04) !important;
  color: #8ea0c8 !important;
  border-color: rgba(255,255,255,0.12) !important;
}
</style>
