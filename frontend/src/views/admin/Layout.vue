<template>
  <div class="admin-layout">
    <!-- Mobile Menu Overlay -->
    <div
      v-if="sidebarOpen"
      class="sidebar-overlay"
      @click="closeSidebar"
    ></div>

    <!-- Mobile Header -->
    <div class="mobile-header">
      <button class="menu-toggle" @click="toggleSidebar" aria-label="Toggle menu">
        <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path d="M4 6H20M4 12H20M4 18H20" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        </svg>
      </button>
      <div class="mobile-brand">
        <svg class="mobile-logo-icon" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
          <rect x="4" y="4" width="40" height="40" rx="8" fill="url(#logo-gradient-mobile)" />
          <path d="M16 18L24 14L32 18V30L24 34L16 30V18Z" stroke="white" stroke-width="2" stroke-linejoin="round" />
          <circle cx="24" cy="24" r="3" fill="white" />
          <defs>
            <linearGradient id="logo-gradient-mobile" x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
              <stop stop-color="#E94560" />
              <stop offset="1" stop-color="#8B5CF6" />
            </linearGradient>
          </defs>
        </svg>
        <span class="mobile-brand-name">MediaStack</span>
      </div>
    </div>

    <!-- Sidebar -->
    <aside class="sidebar" :class="{ 'sidebar-open': sidebarOpen }">
      <!-- Logo & Brand -->
      <div class="brand-section">
        <div class="brand-lockup">
          <div class="logo-container">
            <svg class="logo-icon" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="4" y="4" width="40" height="40" rx="8" fill="url(#logo-gradient)" />
              <path d="M16 18L24 14L32 18V30L24 34L16 30V18Z" stroke="white" stroke-width="2" stroke-linejoin="round" />
              <circle cx="24" cy="24" r="3" fill="white" />
              <defs>
                <linearGradient id="logo-gradient" x1="4" y1="4" x2="44" y2="44" gradientUnits="userSpaceOnUse">
                  <stop stop-color="#E94560" />
                  <stop offset="1" stop-color="#8B5CF6" />
                </linearGradient>
              </defs>
            </svg>
            <span class="live-badge" aria-label="LIVE">
              <span class="pulse-dot"></span>
              <span class="live-text">LIVE</span>
            </span>
          </div>
          <div class="brand-text">
            <h1 class="brand-name">MediaStack</h1>
            <span class="brand-tagline">Live Recording Studio</span>
          </div>
        </div>
      </div>

      <!-- Navigation Menu -->
      <nav class="nav-menu">
        <div class="nav-section">
          <div class="nav-section-title">概览</div>
          <router-link
            v-for="item in generalMenuItems"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            <component :is="item.icon" class="nav-icon" />
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </div>

        <div class="nav-section">
          <div class="nav-section-title">录制控制</div>
          <router-link
            v-for="item in recordingMenuItems"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            <component :is="item.icon" class="nav-icon" />
            <span class="nav-label">{{ item.label }}</span>
            <span v-if="item.badge" class="nav-badge">{{ item.badge }}</span>
          </router-link>
        </div>

        <div class="nav-section">
          <div class="nav-section-title">内容管理</div>
          <router-link
            v-for="item in contentMenuItems"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            <component :is="item.icon" class="nav-icon" />
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </div>

        <div class="nav-section">
          <div class="nav-section-title">系统设置</div>
          <router-link
            v-for="item in systemMenuItems"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            <component :is="item.icon" class="nav-icon" />
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </div>
      </nav>

      <!-- Sidebar Footer -->
      <div class="sidebar-footer">
        <div class="user-profile" @click="handleLogout">
          <div class="user-avatar">
            <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <circle cx="12" cy="8" r="4" stroke="currentColor" stroke-width="2" />
              <path d="M6 21C6 17.134 8.686 14 12 14C15.314 14 18 17.134 18 21" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
            </svg>
          </div>
          <div class="user-info">
            <div class="user-name">Admin</div>
            <div class="user-role">管理员</div>
          </div>
          <div class="logout-sidebar-icon">
            <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="3" y="11" width="10" height="11" rx="2" stroke="currentColor" stroke-width="2"/>
              <path d="M7 11V7C7 5.34315 8.34315 4 10 4H14C15.6569 4 17 5.34315 17 7V11" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
              <path d="M17 15L19 17M17 15V19M17 15H13" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </div>
        </div>
      </div>
    </aside>

    <!-- Main Content Area -->
    <div class="main-container">
      <!-- Top Header -->
      <header class="top-header">
        <div class="header-left">
          <h2 class="page-title">{{ currentPageTitle }}</h2>
        </div>
        <div class="header-right">
          <router-link to="/" class="home-link-btn" title="返回首页">
            <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M3 9L12 2L21 9V20C21 20.5304 20.7893 21.0391 20.4142 21.4142C20.0391 21.7893 19.5304 22 19 22H5C4.46957 22 3.96086 21.7893 3.58579 21.4142C3.21071 21.0391 3 20.5304 3 20V9Z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              <path d="M9 22V12H15V22" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span class="home-text">首页</span>
          </router-link>
          <button @click="handleLogout" class="logout-header-btn" title="登出">
            <svg class="logout-icon" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="3" y="11" width="10" height="11" rx="2" stroke="currentColor" stroke-width="2"/>
              <path d="M7 11V7C7 5.34315 8.34315 4 10 4H14C15.6569 4 17 5.34315 17 7V11" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
              <path d="M17 15L19 17M17 15V19M17 15H13" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span>登出</span>
          </button>
          <SystemStatus />
        </div>
      </header>

      <!-- Page Content -->
      <main class="page-content">
        <router-view v-slot="{ Component, route }">
          <transition name="page-fade">
            <component :is="Component" :key="route.path" />
          </transition>
        </router-view>
      </main>
    </div>

    <!-- Background Effects -->
    <div class="bg-effects">
      <div class="gradient-orb orb-1"></div>
      <div class="gradient-orb orb-2"></div>
      <div class="grid-pattern"></div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, h, ref, type VNode, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox, ElMessage } from 'element-plus'
import { useAuthStore } from '../../stores/auth'
import SystemStatus from '../../components/SystemStatus.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// Logout handler
const handleLogout = async () => {
  try {
    await ElMessageBox.confirm(
      '确定要登出吗？',
      '提示',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning',
      }
    )
    authStore.logout()
    ElMessage.success('已登出')
    // 管理后台登出后跳转到登录页
    router.push('/login')
  } catch {
    // 用户取消
  }
}

// Mobile sidebar state
const sidebarOpen = ref(false)

const toggleSidebar = () => {
  sidebarOpen.value = !sidebarOpen.value
}

const closeSidebar = () => {
  sidebarOpen.value = false
}

// Close sidebar when route changes on mobile
watch(() => route.path, () => {
  if (window.innerWidth < 768) {
    closeSidebar()
  }
})

// Menu Item Type
interface MenuItem {
  path: string
  label: string
  icon: () => VNode
  badge?: string
}

// SVG Icon Components
const IconBroadcast = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('circle', { cx: '12', cy: '12', r: '2', fill: 'currentColor' }),
  h('path', { d: 'M8.5 8.5C9.88071 7.11929 12.1193 7.11929 13.5 8.5M6 6C8.76142 3.23858 13.2386 3.23858 16 6M18.5 8.5C17.1193 7.11929 14.8807 7.11929 13.5 8.5M20 6C17.2386 3.23858 12.7614 3.23858 10 6', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round' })
])

const IconRecord = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('circle', { cx: '12', cy: '12', r: '8', stroke: 'currentColor', 'stroke-width': '2' }),
  h('circle', { cx: '12', cy: '12', r: '4', fill: 'currentColor' })
])

const IconClock = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('circle', { cx: '12', cy: '12', r: '9', stroke: 'currentColor', 'stroke-width': '2' }),
  h('path', { d: 'M12 7V12L15 15', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round' })
])

const IconFolder = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('path', { d: 'M3 7C3 5.89543 3.89543 5 5 5H9L11 7H19C20.1046 7 21 7.89543 21 9V17C21 18.1046 20.1046 19 19 19H5C3.89543 19 3 18.1046 3 17V7Z', stroke: 'currentColor', 'stroke-width': '2' })
])

const IconVideo = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('rect', { x: '2', y: '6', width: '14', height: '12', rx: '2', stroke: 'currentColor', 'stroke-width': '2' }),
  h('path', { d: 'M16 10L22 7V17L16 14V10Z', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linejoin': 'round' })
])

const IconTag = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('path', { d: 'M3 10.5V5C3 3.89543 3.89543 3 5 3H10.5L21 13.5L13.5 21L3 10.5Z', stroke: 'currentColor', 'stroke-width': '2' }),
  h('circle', { cx: '8', cy: '8', r: '1.5', fill: 'currentColor' })
])

const IconGrid = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('rect', { x: '3', y: '3', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('rect', { x: '14', y: '3', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('rect', { x: '3', y: '14', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('rect', { x: '14', y: '14', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' })
])

const IconKey = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('circle', { cx: '8', cy: '15', r: '5', stroke: 'currentColor', 'stroke-width': '2' }),
  h('path', { d: 'M12 11L21 2M21 2H17M21 2V6', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })
])

const IconChart = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('path', { d: 'M3 3V21H21', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round' }),
  h('path', { d: 'M7 14L11 10L15 14L21 8', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })
])

const IconDashboard = () => h('svg', { viewBox: '0 0 24 24', fill: 'none', xmlns: 'http://www.w3.org/2000/svg' }, [
  h('rect', { x: '3', y: '3', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('rect', { x: '3', y: '14', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('rect', { x: '14', y: '3', width: '7', height: '7', rx: '1', stroke: 'currentColor', 'stroke-width': '2' }),
  h('path', { d: 'M14 14L21 14L21 21L14 21Z', stroke: 'currentColor', 'stroke-width': '2' })
])

// Menu Items
const generalMenuItems: MenuItem[] = [
  { path: '/admin/dashboard', label: '仪表盘', icon: IconDashboard }
]

const recordingMenuItems: MenuItem[] = [
  { path: '/admin/sources', label: '直播源管理', icon: IconBroadcast },
  { path: '/admin/tasks', label: '录制任务', icon: IconRecord },
  { path: '/admin/schedules', label: '定时计划', icon: IconClock },
  { path: '/admin/recordings', label: '录制管理', icon: IconFolder }
]

const contentMenuItems: MenuItem[] = [
  { path: '/admin/videos', label: '视频管理', icon: IconVideo },
  { path: '/admin/categories', label: '分类管理', icon: IconGrid },
  { path: '/admin/tags', label: '标签管理', icon: IconTag },
  { path: '/admin/view-codes', label: '观看码管理', icon: IconKey }
]

const systemMenuItems: MenuItem[] = [
  { path: '/admin/system', label: '系统状态', icon: IconChart }
]

const currentPageTitle = computed(() => {
  const allItems = [...generalMenuItems, ...recordingMenuItems, ...contentMenuItems, ...systemMenuItems]
  const current = allItems.find(item => item.path === route.path)
  return current?.label || 'MediaStack'
})
</script>

<style scoped>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

.admin-layout {
  display: flex;
  height: 100vh;
  background: #0a0e1a;
  color: #e4e7eb;
  font-family: var(--font-admin);
  position: relative;
  overflow: hidden;
}

/* Background Effects */
.bg-effects {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
}

.gradient-orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(120px);
  opacity: 0.15;
  animation: float 20s ease-in-out infinite;
}

.orb-1 {
  width: 600px;
  height: 600px;
  background: radial-gradient(circle, #E94560 0%, transparent 70%);
  top: -200px;
  left: -200px;
  animation-delay: 0s;
}

.orb-2 {
  width: 500px;
  height: 500px;
  background: radial-gradient(circle, #8B5CF6 0%, transparent 70%);
  bottom: -150px;
  right: -150px;
  animation-delay: -10s;
}

@keyframes float {
  0%, 100% { transform: translate(0, 0) scale(1); }
  33% { transform: translate(50px, -50px) scale(1.1); }
  66% { transform: translate(-30px, 30px) scale(0.9); }
}

.grid-pattern {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(233, 69, 96, 0.03) 1px, transparent 1px),
    linear-gradient(90deg, rgba(139, 92, 246, 0.03) 1px, transparent 1px);
  background-size: 50px 50px;
  mask-image: radial-gradient(ellipse 80% 50% at 50% 50%, black 40%, transparent 100%);
}

/* Sidebar */
.sidebar {
  width: 200px;
  background: rgba(15, 20, 35, 0.8);
  backdrop-filter: blur(20px);
  border-right: 1px solid rgba(233, 69, 96, 0.1);
  display: flex;
  flex-direction: column;
  position: relative;
  z-index: 10;
  box-shadow: 4px 0 24px rgba(0, 0, 0, 0.3);
}

/* Brand Section */
.brand-section {
  padding: 20px 18px 18px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.brand-lockup {
  display: flex;
  align-items: center;
  gap: 11px;
}

.logo-container {
  position: relative;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
}

.logo-icon {
  display: block;
  width: 100%;
  height: 100%;
  filter: drop-shadow(0 4px 12px rgba(233, 69, 96, 0.4));
}

/* Compact LIVE badge pinned to the logo corner (replaces the oversized status box) */
.live-badge {
  position: absolute;
  right: -7px;
  bottom: -4px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 4px;
  border-radius: 5px;
  background: #E94560;
  border: 1.5px solid #0d1220;
  box-shadow: 0 2px 6px rgba(233, 69, 96, 0.45);
  line-height: 1.2;
}

.pulse-dot {
  width: 4px;
  height: 4px;
  background: #fff;
  border-radius: 50%;
  animation: pulse 2s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.55; transform: scale(0.85); }
}

.live-text {
  font-size: 7.5px;
  font-weight: 700;
  font-family: var(--font-mono);
  color: #fff;
  letter-spacing: 0.4px;
}

.brand-text {
  flex: 1;
  min-width: 0;
}

.brand-name {
  font-size: 18px;
  font-weight: 700;
  font-family: var(--font-mono);
  background: linear-gradient(135deg, #E94560 0%, #8B5CF6 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  letter-spacing: -0.4px;
  line-height: 1.15;
  margin: 0 0 3px;
  white-space: nowrap;
}

.brand-tagline {
  display: block;
  font-size: 10px;
  font-weight: 500;
  font-family: var(--font-sans);
  color: rgba(255, 255, 255, 0.42);
  letter-spacing: 0.2px;
  line-height: 1.2;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Navigation Menu */
.nav-menu {
  flex: 1;
  overflow-y: auto;
  padding: 16px 0;
}

.nav-menu::-webkit-scrollbar {
  width: 4px;
}

.nav-menu::-webkit-scrollbar-track {
  background: transparent;
}

.nav-menu::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.1);
  border-radius: 2px;
}

.nav-section {
  margin-bottom: 24px;
}

.nav-section-title {
  font-size: 11px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.3);
  text-transform: uppercase;
  letter-spacing: 1.5px;
  padding: 0 20px 8px;
  font-family: var(--font-mono);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 20px;
  color: rgba(255, 255, 255, 0.6);
  text-decoration: none;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  margin: 2px 12px;
  border-radius: 8px;
}

.nav-item::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 0;
  background: linear-gradient(180deg, #E94560 0%, #8B5CF6 100%);
  border-radius: 0 2px 2px 0;
  transition: height 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.nav-item:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.05);
}

.nav-item:hover::before {
  height: 60%;
}

.nav-item.active {
  color: #fff;
  background: rgba(233, 69, 96, 0.15);
  border: 1px solid rgba(233, 69, 96, 0.2);
}

.nav-item.active::before {
  height: 80%;
}

.nav-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}

.nav-label {
  flex: 1;
  font-size: 14px;
  font-weight: 500;
}

.nav-badge {
  padding: 2px 8px;
  background: rgba(233, 69, 96, 0.2);
  color: #E94560;
  font-size: 11px;
  font-weight: 600;
  border-radius: 10px;
  font-family: var(--font-mono);
}

/* Sidebar Footer */
.sidebar-footer {
  padding: 16px 20px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.user-profile {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  background: rgba(255, 255, 255, 0.03);
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.05);
  transition: all 0.3s ease;
  cursor: pointer;
}

.user-profile:hover {
  background: rgba(255, 255, 255, 0.05);
  border-color: rgba(233, 69, 96, 0.3);
}

.user-avatar {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: linear-gradient(135deg, #E94560 0%, #8B5CF6 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
}

.user-avatar svg {
  width: 20px;
  height: 20px;
}

.user-info {
  flex: 1;
}
.logout-sidebar-icon {
  width: 32px;
  height: 32px;
  border-radius: 6px;
  background: rgba(233, 69, 96, 0.1);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #E94560;
  transition: all 0.3s ease;
}

.user-profile:hover .logout-sidebar-icon {
  background: rgba(233, 69, 96, 0.2);
}

.logout-sidebar-icon svg {
  width: 16px;
  height: 16px;
}

.user-name {
  font-size: 14px;
  font-weight: 600;
  color: #fff;
}

.user-role {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.4);
}

/* Main Container */
.main-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  position: relative;
  z-index: 1;
  overflow: hidden;
}

/* Top Header */
.top-header {
  height: 72px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 32px;
  background: rgba(15, 20, 35, 0.6);
  backdrop-filter: blur(20px);
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  position: relative;
  z-index: 10;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}

.page-title {
  font-size: 24px;
  font-weight: 600;
  color: #fff;
  margin: 0;
  font-family: var(--font-sans);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.home-link-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  color: rgba(255, 255, 255, 0.7);
  text-decoration: none;
  transition: all 0.3s ease;
  font-size: 14px;
  font-weight: 500;
}

.home-link-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  border-color: rgba(233, 69, 96, 0.3);
  color: white;
}

.home-link-btn svg {
  width: 18px;
  height: 18px;
}

.home-text {
  font-size: 14px;
}

.logout-header-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: rgba(233, 69, 96, 0.1);
  border: 1px solid rgba(233, 69, 96, 0.3);
  border-radius: 8px;
  color: #E94560;
  transition: all 0.3s ease;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.logout-header-btn:hover {
  background: rgba(233, 69, 96, 0.2);
  border-color: rgba(233, 69, 96, 0.5);
  transform: translateY(-1px);
}

.logout-icon {
  width: 18px;
  height: 18px;
}

/* Page Content */
.page-content {
  flex: 1;
  overflow-y: auto;
  padding: 32px;
  position: relative;
}

.page-content::-webkit-scrollbar {
  width: 8px;
}

.page-content::-webkit-scrollbar-track {
  background: rgba(255, 255, 255, 0.02);
}

.page-content::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.1);
  border-radius: 4px;
}

.page-content::-webkit-scrollbar-thumb:hover {
  background: rgba(255, 255, 255, 0.15);
}

/* Page Transition */
.page-fade-enter-active,
.page-fade-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.page-fade-enter-from {
  opacity: 0;
  transform: translateY(12px);
}

.page-fade-leave-to {
  opacity: 0;
  transform: translateY(-12px);
}

.page-fade-leave-active {
  position: absolute;
  width: 100%;
  pointer-events: none;
}

/* ==================== Mobile Responsive ==================== */

@media (max-width: 768px) {
  /* Mobile Header */
  .mobile-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    background: rgba(15, 20, 35, 0.95);
    backdrop-filter: blur(20px);
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 100;
  }

  .menu-toggle {
    width: 40px;
    height: 40px;
    border: none;
    background: rgba(255, 255, 255, 0.05);
    border-radius: 8px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    transition: all 0.2s ease;
  }

  .menu-toggle:hover {
    background: rgba(255, 255, 255, 0.1);
  }

  .menu-toggle svg {
    width: 24px;
    height: 24px;
  }

  .mobile-brand {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .mobile-logo-icon {
    width: 32px;
    height: 32px;
  }

  .mobile-brand-name {
    font-size: 16px;
    font-weight: 700;
    font-family: var(--font-mono);
    background: linear-gradient(135deg, #E94560 0%, #8B5CF6 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    background-clip: text;
  }

  /* Sidebar Overlay */
  .sidebar-overlay {
    display: block;
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.6);
    z-index: 150;
    animation: fadeIn 0.3s ease;
  }

  @keyframes fadeIn {
    from { opacity: 0; }
    to { opacity: 1; }
  }

  /* Sidebar */
  .sidebar {
    position: fixed;
    left: 0;
    top: 0;
    bottom: 0;
    width: 280px;
    max-width: 85vw;
    transform: translateX(-100%);
    transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
    z-index: 200;
  }

  .sidebar.sidebar-open {
    transform: translateX(0);
  }

  /* Brand Section - hide on mobile since we have mobile header */
  .sidebar .brand-section {
    padding-top: 60px;
  }

  /* Main Container */
  .main-container {
    padding-top: 60px;
  }

  /* Top Header - hide on mobile */
  .top-header {
    display: none;
  }

  /* Page Content */
  .page-content {
    padding: 16px;
  }

  .page-title {
    font-size: 18px;
  }

  /* Nav items - larger touch targets */
  .nav-item {
    padding: 14px 16px;
    margin: 2px 8px;
  }

  .nav-section-title {
    padding: 0 16px 8px;
  }

  /* Hide user info text on mobile */
  .user-info {
    display: none;
  }

  .user-profile {
    justify-content: center;
    padding: 8px;
  }

  .user-avatar {
    width: 32px;
.logout-sidebar-icon {    width: 28px;    height: 28px;  }  .logout-sidebar-icon svg {    width: 14px;    height: 14px;  }
    height: 32px;
  }

  /* Home link button mobile adjustments */
  .home-text {
    display: none;
  }

  .home-link-btn {
    padding: 8px;
  }

  .home-link-btn svg {
    width: 20px;
    height: 20px;
  }

  .logout-header-btn span {
    display: none;
  }

  .logout-header-btn {
    padding: 8px;
  }

  .logout-icon {
    width: 20px;
    height: 20px;
  }
}

@media (min-width: 769px) {
  .mobile-header {
    display: none;
  }

  .sidebar-overlay {
    display: none;
  }
}

/* Small phones */
@media (max-width: 380px) {
  .page-content {
    padding: 12px;
  }

  .mobile-brand-name {
    font-size: 14px;
  }
}
</style>
