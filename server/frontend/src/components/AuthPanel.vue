<template>
  <section class="auth-panel" :class="{ compact: store.user }">
    <div class="auth-head">
      <div>
        <p class="eyebrow">Account</p>
        <h2>{{ store.user ? store.user.display_name : '登录记录偏好' }}</h2>
      </div>
      <button v-if="store.user" type="button" title="退出登录" @click="store.logout">
        <LogOut :size="17" />
      </button>
    </div>

    <form v-if="!store.user" class="auth-form" @submit.prevent="submit">
      <div class="mode-tabs">
        <button type="button" :class="{ active: mode === 'login' }" @click="mode = 'login'">登录</button>
        <button type="button" :class="{ active: mode === 'register' }" @click="mode = 'register'">注册</button>
      </div>
      <input v-model="username" autocomplete="username" placeholder="用户名" />
      <input v-model="password" autocomplete="current-password" type="password" placeholder="密码" />
      <input v-if="mode === 'register'" v-model="displayName" placeholder="显示名" />
      <button type="submit" :disabled="store.authLoading || !username || !password">
        <UserRoundPlus v-if="mode === 'register'" :size="16" />
        <LogIn v-else :size="16" />
        <span>{{ mode === 'register' ? '创建账号' : '登录' }}</span>
      </button>
      <p class="auth-hint">演示账号：user001 / demo123456</p>
    </form>

    <div v-else class="profile-panel compact-profile">
      <div class="profile-compact-line">
        <span>{{ store.profile?.history_count || 0 }} 次规划</span>
        <span>{{ store.profile?.budget_rmb ? `${store.profile.budget_rmb} 元预算` : '画像待沉淀' }}</span>
      </div>
      <details class="profile-details">
        <summary>用户画像</summary>
        <div class="profile-grid">
          <span>节奏</span><strong>{{ store.profile?.travel_pace || '适中' }}</strong>
          <span>预算</span><strong>{{ store.profile?.budget_rmb ? `${store.profile.budget_rmb} 元` : '未沉淀' }}</strong>
          <span>历史</span><strong>{{ store.profile?.history_count || 0 }} 次</strong>
        </div>
        <div class="mini-tags" v-if="visibleTags.length">
          <span v-for="tag in visibleTags" :key="tag">{{ tag }}</span>
        </div>
      </details>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { LogIn, LogOut, UserRoundPlus } from 'lucide-vue-next'
import { useRouteStore } from '../stores/routeStore'

const store = useRouteStore()
const mode = ref<'login' | 'register'>('login')
const username = ref('user001')
const password = ref('demo123456')
const displayName = ref('')

const visibleTags = computed(() => {
  const profile = store.profile
  if (!profile) return []
  return [
    ...profile.preferred_districts.slice(0, 3),
    ...profile.preferred_categories.slice(0, 3),
    ...profile.preference_tags.slice(0, 5)
  ].slice(0, 10)
})

function submit() {
  if (mode.value === 'register') {
    store.register(username.value, password.value, displayName.value)
  } else {
    store.login(username.value, password.value)
  }
}
</script>
