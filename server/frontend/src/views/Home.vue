<template>
  <main class="app-frame">
    <ChatBox
      :windows="store.windows"
      :active-window-id="store.activeWindowId"
      :conversations="store.conversations"
      :messages="store.messages"
      :status-steps="store.statusSteps"
      :loading="store.loading"
      :has-route="Boolean(store.routeResult)"
      @send="store.send"
      @new-window="store.newWindow"
      @switch-window="store.switchWindow"
      @open-conversation="store.openConversation"
      @delete-conversation="store.deleteConversation"
      @export-markdown="store.exportMarkdown"
      @export-pdf="store.exportPdf"
    />
    <section class="route-workspace">
      <AuthPanel />
      <MapView :result="store.routeResult" />
      <TimelineCard :result="store.routeResult" />
      <div class="empty-state" v-if="!store.routeResult">
        <MapPinned :size="26" />
        <span>等待生成路线</span>
      </div>
    </section>
  </main>
</template>

<script setup lang="ts">
import { MapPinned } from 'lucide-vue-next'
import { onMounted } from 'vue'
import AuthPanel from '../components/AuthPanel.vue'
import ChatBox from '../components/ChatBox.vue'
import MapView from '../components/MapView.vue'
import TimelineCard from '../components/TimelineCard.vue'
import { useRouteStore } from '../stores/routeStore'

const store = useRouteStore()

onMounted(() => {
  store.bootstrap()
})
</script>
