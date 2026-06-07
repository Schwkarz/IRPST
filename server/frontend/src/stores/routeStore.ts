import { defineStore } from 'pinia'
import {
  createConversation,
  deleteConversation as deleteConversationApi,
  fetchConversation,
  fetchConversations,
  fetchHistory,
  fetchMe,
  fetchProfile,
  login,
  planRoute,
  register,
  setAuthToken,
  type ConversationSummary,
  type RouteResponse,
  type RouteStop,
  type UserHistoryItem,
  type UserProfile,
  type UserPublic
} from '../api/client'

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
}

export interface ChatWindow {
  id: string
  title: string
  messages: ChatMessage[]
  routeResult: RouteResponse | null
  updatedAt: string
}

interface RouteState {
  windows: ChatWindow[]
  activeWindowId: string
  conversations: ConversationSummary[]
  statusSteps: string[]
  loading: boolean
  authLoading: boolean
  error: string
  token: string
  user: UserPublic | null
  profile: UserProfile | null
  history: UserHistoryItem[]
}

let nextId = 1

function welcomeMessage(): ChatMessage {
  return {
    id: nextId++,
    role: 'assistant',
    content: '这是一个独立路线窗口。先说完整需求，后续可以直接补充“预算300”“换成少排队”等条件，我会在当前窗口的上一版方案上调整。'
  }
}

function localWindow(): ChatWindow {
  const id = `local_${Date.now()}_${Math.random().toString(16).slice(2)}`
  return {
    id,
    title: '新的路线窗口',
    messages: [welcomeMessage()],
    routeResult: null,
    updatedAt: new Date().toISOString()
  }
}

function escapeXml(value: string) {
  return value.replace(/[<>&'"]/g, (char) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' }[char] || char))
}

function downloadText(filename: string, content: string, type: string) {
  const blob = new Blob([content], { type })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

export const useRouteStore = defineStore('route', {
  state: (): RouteState => {
    const firstWindow = localWindow()
    return {
      windows: [firstWindow],
      activeWindowId: firstWindow.id,
      conversations: [],
      statusSteps: [],
      loading: false,
      authLoading: false,
      error: '',
      token: localStorage.getItem('route_token') || '',
      user: null,
      profile: null,
      history: []
    }
  },
  getters: {
    activeWindow(state): ChatWindow {
      return state.windows.find((window) => window.id === state.activeWindowId) || state.windows[0]
    },
    messages(): ChatMessage[] {
      return this.activeWindow?.messages || []
    },
    routeResult(): RouteResponse | null {
      return this.activeWindow?.routeResult || null
    }
  },
  actions: {
    async bootstrap() {
      if (!this.token) return
      setAuthToken(this.token)
      try {
        const [user, profile, history, conversations] = await Promise.all([fetchMe(), fetchProfile(), fetchHistory(), fetchConversations()])
        this.user = user
        this.profile = profile
        this.history = history
        this.conversations = conversations
        if (conversations.length) {
          await this.openConversation(conversations[0].conversation_id)
        }
      } catch {
        this.logout()
      }
    },
    async login(username: string, password: string) {
      this.authLoading = true
      this.error = ''
      try {
        const response = await login(username, password)
        this.applyAuth(response.token, response.user, response.profile, response.history)
        this.conversations = await fetchConversations()
        if (this.conversations.length) {
          await this.openConversation(this.conversations[0].conversation_id)
        }
      } catch (error) {
        this.error = error instanceof Error ? error.message : '登录失败'
      } finally {
        this.authLoading = false
      }
    },
    async register(username: string, password: string, displayName?: string) {
      this.authLoading = true
      this.error = ''
      try {
        const response = await register(username, password, displayName)
        this.applyAuth(response.token, response.user, response.profile, response.history)
        await this.newWindow()
      } catch (error) {
        this.error = error instanceof Error ? error.message : '注册失败'
      } finally {
        this.authLoading = false
      }
    },
    applyAuth(token: string, user: UserPublic, profile: UserProfile, history: UserHistoryItem[]) {
      this.token = token
      this.user = user
      this.profile = profile
      this.history = history
      localStorage.setItem('route_token', token)
      setAuthToken(token)
      this.activeWindow.messages.push({ id: nextId++, role: 'system', content: `${user.display_name} 已登录。每个路线窗口会独立记录上下文、历史和画像。` })
    },
    logout() {
      this.token = ''
      this.user = null
      this.profile = null
      this.history = []
      this.conversations = []
      localStorage.removeItem('route_token')
      setAuthToken('')
    },
    async newWindow() {
      if (this.token) {
        const conversation = await createConversation()
        this.conversations = [conversation, ...this.conversations.filter((item) => item.conversation_id !== conversation.conversation_id)]
        this.windows.unshift({ id: conversation.conversation_id, title: conversation.title, messages: [welcomeMessage()], routeResult: null, updatedAt: conversation.updated_at })
        this.activeWindowId = conversation.conversation_id
        return
      }
      const window = localWindow()
      this.windows.unshift(window)
      this.activeWindowId = window.id
    },
    async openConversation(conversationId: string) {
      const existing = this.windows.find((window) => window.id === conversationId)
      if (existing) {
        this.activeWindowId = conversationId
        return
      }
      const detail = await fetchConversation(conversationId)
      this.windows.unshift({
        id: detail.conversation.conversation_id,
        title: detail.conversation.title,
        messages: detail.messages.length
          ? detail.messages.map((message) => ({ id: nextId++, role: message.role, content: message.content }))
          : [welcomeMessage()],
        routeResult: detail.last_response,
        updatedAt: detail.conversation.updated_at
      })
      this.activeWindowId = detail.conversation.conversation_id
    },
    switchWindow(windowId: string) {
      this.activeWindowId = windowId
    },
    async deleteConversation(conversationId: string) {
      if (!conversationId || conversationId.startsWith('local_')) return
      try {
        await deleteConversationApi(conversationId)
        this.conversations = this.conversations.filter((item) => item.conversation_id !== conversationId)
        this.history = this.history.filter((item) => (item as UserHistoryItem & { conversation_id?: string }).conversation_id !== conversationId)
        this.windows = this.windows.filter((window) => window.id !== conversationId)
        if (this.activeWindowId === conversationId) {
          if (this.windows.length) {
            this.activeWindowId = this.windows[0].id
          } else if (this.conversations.length) {
            await this.openConversation(this.conversations[0].conversation_id)
          } else {
            const window = localWindow()
            this.windows = [window]
            this.activeWindowId = window.id
          }
        }
        if (this.token) {
          const [history, conversations] = await Promise.all([fetchHistory(), fetchConversations()])
          this.history = history
          this.conversations = conversations
        }
      } catch (error) {
        this.error = error instanceof Error ? error.message : '删除会话失败'
      }
    },
    conversationContext(window: ChatWindow): string {
      const userMessages = window.messages.filter((message) => message.role === 'user').map((message) => message.content)
      const lastIntent = window.routeResult?.intent
      const summary = window.routeResult?.summary
      const routePlaces = window.routeResult?.route?.map((stop) => `${stop.district || ''}${stop.sub_area || ''}｜${stop.name}`) || []
      return [
        userMessages.length ? `历史用户需求：${userMessages.slice(-4).join('；')}` : '',
        lastIntent ? `上一版结构化意图：${JSON.stringify(lastIntent)}` : '',
        summary ? `上一版路线摘要：${summary}` : '',
        routePlaces.length ? `上一版路线站点：${routePlaces.join('；')}` : ''
      ]
        .filter(Boolean)
        .join('\n')
    },
    async send(text: string) {
      const message = text.trim()
      if (!message || this.loading) return

      const window = this.activeWindow
      const previousContext = this.conversationContext(window)
      window.messages.push({ id: nextId++, role: 'user', content: message })
      window.updatedAt = new Date().toISOString()
      if (window.title === '新的路线窗口') {
        window.title = message.slice(0, 18)
      }
      this.error = ''
      this.loading = true
      this.statusSteps = ['正在读取当前窗口记忆', '正在解析自然语言意图', '正在从历史评价中检索...']

      try {
        const response = await planRoute({
          message,
          conversation_id: window.id.startsWith('local_') ? undefined : window.id,
          conversation_context: previousContext
        })
        if (response.conversation_id && window.id !== response.conversation_id) {
          window.id = response.conversation_id
          this.activeWindowId = response.conversation_id
        }
        window.routeResult = response
        window.updatedAt = new Date().toISOString()
        this.statusSteps = response.status_steps
        window.messages.push({ id: nextId++, role: 'assistant', content: response.message })
        if (this.token) {
          const [profile, history, conversations] = await Promise.all([fetchProfile(), fetchHistory(), fetchConversations()])
          this.profile = profile
          this.history = history
          this.conversations = conversations
        }
      } catch (error) {
        const content = error instanceof Error ? error.message : '请求失败'
        this.error = content
        window.messages.push({ id: nextId++, role: 'assistant', content: `路线生成失败：${content}` })
      } finally {
        this.loading = false
      }
    },
    routeMarkdown(): string {
      const result = this.routeResult
      if (!result) return ''
      const mapSvg = this.routeSvg(result.route)
      const encodedMap = btoa(unescape(encodeURIComponent(mapSvg)))
      const lines = [
        `# ${result.summary}`,
        '',
        `![路线地图示意](data:image/svg+xml;base64,${encodedMap})`,
        '',
        '## 方案说明',
        '',
        result.message,
        '',
        '## 地图描述',
        '',
        this.mapDescription(result.route),
        '',
        '## 店铺与点位',
        ''
      ]
      result.route.forEach((stop, index) => {
        lines.push(
          `### ${index + 1}. ${stop.name}`,
          '',
          `- 区域：${stop.district || '未知'} ${stop.sub_area || ''}`,
          `- 地址：${stop.address || '暂无地址'}`,
          `- 坐标：${stop.location.lat.toFixed(6)}, ${stop.location.lng.toFixed(6)}`,
          `- 到达：${stop.arrival_time}，停留 ${stop.stay_minutes} 分钟`,
          `- 建议预留：${stop.estimated_spend_rmb ?? stop.avg_price_rmb} 元，参考人均：${stop.avg_price_rmb} 元，营业：${stop.business_hours}`,
          `- 简介：${this.stopIntro(stop)}`,
          ''
        )
      })
      return lines.join('\n')
    },
    routeSvg(stops: RouteStop[]): string {
      const width = 960
      const height = 520
      const pad = 70
      if (!stops.length) {
        return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"></svg>`
      }
      const lats = stops.map((stop) => stop.location.lat)
      const lngs = stops.map((stop) => stop.location.lng)
      const minLat = Math.min(...lats)
      const maxLat = Math.max(...lats)
      const minLng = Math.min(...lngs)
      const maxLng = Math.max(...lngs)
      const scaleX = (lng: number) => pad + ((lng - minLng) / Math.max(maxLng - minLng, 0.001)) * (width - pad * 2)
      const scaleY = (lat: number) => height - pad - ((lat - minLat) / Math.max(maxLat - minLat, 0.001)) * (height - pad * 2)
      const points = stops.map((stop) => `${scaleX(stop.location.lng)},${scaleY(stop.location.lat)}`).join(' ')
      const nodes = stops
        .map((stop, index) => {
          const x = scaleX(stop.location.lng)
          const y = scaleY(stop.location.lat)
          return `<g><circle cx="${x}" cy="${y}" r="18" fill="#0f766e"/><text x="${x}" y="${y + 5}" text-anchor="middle" font-size="15" fill="#fff">${index + 1}</text><text x="${x + 24}" y="${y - 4}" font-size="15" fill="#172033">${escapeXml(stop.name)}</text><text x="${x + 24}" y="${y + 16}" font-size="12" fill="#536173">${stop.location.lat.toFixed(5)}, ${stop.location.lng.toFixed(5)}</text></g>`
        })
        .join('')
      return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="100%" height="100%" fill="#eff6f5"/><text x="32" y="40" font-size="22" fill="#172033">路线地图示意</text><polyline points="${points}" fill="none" stroke="#0f766e" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>${nodes}</svg>`
    },
    stopIntro(stop: RouteStop): string {
      const tags = stop.tags.slice(0, 4).join('、')
      const highlights = stop.highlights.slice(0, 3).join('、')
      return `${stop.category}点位，${highlights || stop.reason}。标签：${tags || '暂无'}。${stop.review_highlight || ''}`
    },
    mapDescription(stops: RouteStop[]): string {
      if (!stops.length) return '暂无地图路线。'
      return stops
        .map((stop, index) => `${index + 1}. ${stop.name} 位于 ${stop.district || ''}${stop.sub_area || ''}，坐标 ${stop.location.lat.toFixed(6)}, ${stop.location.lng.toFixed(6)}`)
        .join('\n')
    },
    exportMarkdown() {
      const content = this.routeMarkdown()
      if (!content) return
      downloadText(`${this.activeWindow.title || '路线方案'}.md`, content, 'text/markdown;charset=utf-8')
    },
    exportPdf() {
      const result = this.routeResult
      if (!result) return
      const svg = this.routeSvg(result.route)
      const rows = result.route
        .map(
          (stop, index) =>
            `<section><h2>${index + 1}. ${escapeXml(stop.name)}</h2><p>${escapeXml(stop.address || '')}</p><p>建议预留：${stop.estimated_spend_rmb ?? stop.avg_price_rmb} 元｜参考人均：${stop.avg_price_rmb} 元</p><p>坐标：${stop.location.lat.toFixed(6)}, ${stop.location.lng.toFixed(6)}</p><p>${escapeXml(this.stopIntro(stop))}</p></section>`
        )
        .join('')
      const printWindow = window.open('', '_blank')
      if (!printWindow) return
      printWindow.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${escapeXml(result.summary)}</title><style>body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#172033;margin:28px;}svg{width:100%;height:auto;border:1px solid #d9e5e2;border-radius:8px;}section{break-inside:avoid;margin:18px 0;padding:12px;border:1px solid #e1e7e5;border-radius:8px;}h1{font-size:24px;}h2{font-size:18px;}p{line-height:1.6;}</style></head><body><h1>${escapeXml(result.summary)}</h1>${svg}<h2>方案说明</h2><p>${escapeXml(result.message).replace(/\n/g, '<br>')}</p><h2>地图描述</h2><p>${escapeXml(this.mapDescription(result.route)).replace(/\n/g, '<br>')}</p>${rows}</body></html>`)
      printWindow.document.close()
      printWindow.focus()
      setTimeout(() => printWindow.print(), 300)
    }
  }
})
