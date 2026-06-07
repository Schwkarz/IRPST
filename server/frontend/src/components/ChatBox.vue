<template>
  <aside class="chat-shell">
    <div class="chat-header">
      <div>
        <p class="eyebrow">Route Planner</p>
        <h1>路线助手</h1>
      </div>
      <div class="model-pill">LongCat 2.0</div>
    </div>

    <div class="window-toolbar">
      <button type="button" title="新建路线窗口" @click="$emit('new-window')">
        <Plus :size="16" />
        <span>新建</span>
      </button>
      <button type="button" title="导出 Markdown" :disabled="!hasRoute" @click="$emit('export-markdown')">
        <FileText :size="16" />
      </button>
      <button type="button" title="导出 PDF" :disabled="!hasRoute" @click="$emit('export-pdf')">
        <Printer :size="16" />
      </button>
    </div>

    <div class="window-tabs">
      <button
        v-for="window in windows"
        :key="window.id"
        type="button"
        :class="{ active: window.id === activeWindowId }"
        @click="$emit('switch-window', window.id)"
      >
        <span>{{ window.title }}</span>
      </button>
    </div>


    <section class="conversation-history" v-if="conversations.length">
      <div class="conversation-history-head">
        <span>历史对话</span>
        <small>{{ conversations.length }}</small>
      </div>
      <article
        v-for="conversation in conversations.slice(0, 8)"
        :key="conversation.conversation_id"
        class="conversation-item"
        :class="{ active: conversation.conversation_id === activeWindowId }"
      >
        <button type="button" class="conversation-open" @click="$emit('open-conversation', conversation.conversation_id)">
          <MessageSquareText :size="14" />
          <span>
            <strong>{{ conversation.title }}</strong>
            <small>{{ conversation.last_summary || '尚未生成路线' }}</small>
          </span>
        </button>
        <button
          type="button"
          class="conversation-delete"
          title="删除历史对话"
          @click="$emit('delete-conversation', conversation.conversation_id)"
        >
          <Trash2 :size="14" />
        </button>
      </article>
    </section>

    <div ref="scrollBox" class="message-list">
      <TransitionGroup name="bubble">
        <article
          v-for="message in messages"
          :key="message.id"
          class="message-row"
          :class="message.role"
        >
          <div class="bubble" v-html="render(message.content)" />
        </article>
      </TransitionGroup>
      <article v-if="loading" class="message-row assistant">
        <div class="bubble typing">
          <span>正在思考</span>
          <span class="cursor" />
        </div>
      </article>
    </div>

    <div class="status-strip" v-if="statusSteps.length">
      <TransitionGroup name="status">
        <span v-for="step in statusSteps" :key="step">{{ step }}</span>
      </TransitionGroup>
    </div>

    <form class="composer" @submit.prevent="submit">
      <textarea
        v-model="draft"
        rows="3"
        placeholder="今晚 6 点后，预算 300，想吃饭逛街"
        @keydown.enter.exact.prevent="submit"
      />
      <button type="submit" :disabled="loading || !draft.trim()" title="发送">
        <SendHorizontal :size="20" />
      </button>
    </form>
  </aside>
</template>

<script setup lang="ts">
import MarkdownIt from 'markdown-it'
import { FileText, MessageSquareText, Plus, Printer, SendHorizontal, Trash2 } from 'lucide-vue-next'
import { nextTick, ref, watch } from 'vue'
import type { ConversationSummary } from '../api/client'
import type { ChatMessage, ChatWindow } from '../stores/routeStore'

const props = defineProps<{
  windows: ChatWindow[]
  activeWindowId: string
  conversations: ConversationSummary[]
  messages: ChatMessage[]
  statusSteps: string[]
  loading: boolean
  hasRoute: boolean
}>()

const emit = defineEmits<{
  send: [value: string]
  'new-window': []
  'switch-window': [value: string]
  'open-conversation': [value: string]
  'delete-conversation': [value: string]
  'export-markdown': []
  'export-pdf': []
}>()

const draft = ref('')
const scrollBox = ref<HTMLElement | null>(null)
const markdown = new MarkdownIt({ html: false, linkify: true, breaks: true })

function render(content: string) {
  return markdown.render(content)
}

function submit() {
  const value = draft.value.trim()
  if (!value || props.loading) return
  emit('send', value)
  draft.value = ''
}

watch(
  () => props.messages.length + Number(props.loading),
  async () => {
    await nextTick()
    if (scrollBox.value) {
      scrollBox.value.scrollTop = scrollBox.value.scrollHeight
    }
  }
)
</script>
