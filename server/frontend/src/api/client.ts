import axios from 'axios'

export interface GeoPoint {
  lat: number
  lng: number
}

export interface Intent {
  travel_pace: string
  time_budget_min: number
  budget_rmb: number | null
  preferences: string[]
  aversions: string[]
  categories: string[]
  districts: string[]
  start_time: string
  raw: Record<string, unknown>
}

export interface RouteStop {
  poi_id: string
  name: string
  category: string
  sub_category?: string | null
  district: string | null
  sub_area: string | null
  address: string | null
  location: GeoPoint
  arrival_time: string
  stay_minutes: number
  travel_minutes_from_previous: number
  distance_km_from_previous: number
  avg_price_rmb: number
  estimated_spend_rmb?: number | null
  business_hours: string
  tags: string[]
  highlights: string[]
  queue_level: number | null
  crowd_level: number | null
  transit: string | null
  match_score: number
  reason: string
  review_highlight: string | null
}

export interface RouteResponse {
  conversation_id: string | null
  message: string
  summary: string
  intent: Intent
  status_steps: string[]
  route: RouteStop[]
  polyline: GeoPoint[]
  total_time_min: number
  total_cost_rmb: number
  fallback_used: boolean
}

export interface ChatPayload {
  message: string
  conversation_id?: string
  conversation_context?: string
  start_time?: string
  time_budget_min?: number
  budget_rmb?: number
}

export interface UserPublic {
  user_id: string
  username: string
  display_name: string
  created_at: string
}

export interface UserProfile {
  user_id: string
  travel_pace: string
  preferred_categories: string[]
  preference_tags: string[]
  aversion_tags: string[]
  preferred_districts: string[]
  budget_rmb: number | null
  history_count: number
  updated_at: string | null
}

export interface UserHistoryItem {
  history_id: string
  user_id: string
  conversation_id?: string | null
  message: string
  summary: string
  route_names: string[]
  route_poi_ids: string[]
  intent: Record<string, unknown>
  total_time_min: number
  total_cost_rmb: number
  created_at: string
}

export interface AuthResponse {
  token: string
  user: UserPublic
  profile: UserProfile
  history: UserHistoryItem[]
}

export interface ConversationSummary {
  conversation_id: string
  user_id: string
  title: string
  last_summary: string | null
  created_at: string
  updated_at: string
}

export interface ConversationMessage {
  message_id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  created_at: string
}

export interface ConversationDetail {
  conversation: ConversationSummary
  messages: ConversationMessage[]
  last_response: RouteResponse | null
}

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 90000
})

export function setAuthToken(token: string) {
  if (token) {
    api.defaults.headers.common.Authorization = `Bearer ${token}`
  } else {
    delete api.defaults.headers.common.Authorization
  }
}

export async function planRoute(payload: ChatPayload): Promise<RouteResponse> {
  const { data } = await api.post<RouteResponse>('/chat', payload)
  return data
}

export async function login(username: string, password: string): Promise<AuthResponse> {
  const { data } = await api.post<AuthResponse>('/auth/login', { username, password })
  return data
}

export async function register(username: string, password: string, display_name?: string): Promise<AuthResponse> {
  const { data } = await api.post<AuthResponse>('/auth/register', { username, password, display_name })
  return data
}

export async function fetchProfile(): Promise<UserProfile> {
  const { data } = await api.get<UserProfile>('/users/me/profile')
  return data
}

export async function fetchMe(): Promise<UserPublic> {
  const { data } = await api.get<UserPublic>('/auth/me')
  return data
}

export async function fetchHistory(): Promise<UserHistoryItem[]> {
  const { data } = await api.get<UserHistoryItem[]>('/users/me/history')
  return data
}

export async function fetchConversations(): Promise<ConversationSummary[]> {
  const { data } = await api.get<ConversationSummary[]>('/conversations')
  return data
}

export async function createConversation(): Promise<ConversationSummary> {
  const { data } = await api.post<ConversationSummary>('/conversations')
  return data
}

export async function fetchConversation(conversationId: string): Promise<ConversationDetail> {
  const { data } = await api.get<ConversationDetail>(`/conversations/${conversationId}`)
  return data
}


export async function deleteConversation(conversationId: string): Promise<void> {
  await api.delete(`/conversations/${conversationId}`)
}
