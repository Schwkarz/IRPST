<template>
  <section class="map-panel">
    <div ref="mapEl" class="leaflet-host" />
    <div class="map-summary" v-if="result">
      <div>
        <p>{{ result.summary }}</p>
        <span>总时长 {{ result.total_time_min }} 分钟 · 预计 {{ result.total_cost_rmb }} 元</span>
      </div>
      <button type="button" title="重新适配地图" @click="fitRoute">
        <Maximize2 :size="18" />
      </button>
    </div>

    <div class="stop-briefs" v-if="result?.route.length">
      <article v-for="(stop, index) in result.route" :key="stop.poi_id" :class="{ active: stop.poi_id === selectedStopId }">
        <div class="stop-brief-copy">
          <strong>{{ index + 1 }}. {{ stop.name }}</strong>
          <span>{{ stop.district || stop.category }}{{ stop.sub_area ? ' · ' + stop.sub_area : '' }} · {{ stop.arrival_time }}</span>
        </div>
        <div class="stop-brief-actions">
          <button type="button" @click="focusStop(stop.poi_id)">定位</button>
          <button type="button" @click="selectedStopId = stop.poi_id">查看详情</button>
        </div>
      </article>
    </div>

    <section class="stop-detail" v-if="selectedStop">
      <div class="stop-detail-head">
        <div>
          <p class="eyebrow">Place Detail</p>
          <h3>{{ selectedStop.name }}</h3>
        </div>
        <button type="button" title="定位到该地点" @click="focusStop(selectedStop.poi_id)">
          <MapPinned :size="16" />
        </button>
      </div>
      <p class="stop-detail-intro">{{ selectedStop.reason }}</p>
      <dl class="stop-detail-grid">
        <div>
          <dt>区域</dt>
          <dd>{{ selectedStop.district || '未知区域' }}{{ selectedStop.sub_area ? ' · ' + selectedStop.sub_area : '' }}</dd>
        </div>
        <div>
          <dt>到达</dt>
          <dd>{{ selectedStop.arrival_time }} · 停留 {{ selectedStop.stay_minutes }} 分钟</dd>
        </div>
        <div>
          <dt>建议预留</dt>
          <dd>{{ selectedStop.estimated_spend_rmb ?? selectedStop.avg_price_rmb }} 元</dd>
        </div>
        <div>
          <dt>营业时间</dt>
          <dd>{{ selectedStop.business_hours }}</dd>
        </div>
        <div class="wide">
          <dt>地址</dt>
          <dd>{{ selectedStop.address || '暂无地址' }}</dd>
        </div>
        <div class="wide" v-if="selectedStop.transit">
          <dt>交通</dt>
          <dd>{{ selectedStop.transit }}</dd>
        </div>
      </dl>
      <p class="stop-detail-copy">{{ detailIntro(selectedStop) }}</p>
      <blockquote v-if="selectedStop.review_highlight">{{ selectedStop.review_highlight }}</blockquote>
      <div class="tag-row">
        <span v-for="tag in selectedStop.tags.slice(0, 5)" :key="tag">{{ tag }}</span>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import L from 'leaflet'
import { MapPinned, Maximize2 } from 'lucide-vue-next'
import { computed, onMounted, ref, watch } from 'vue'
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'
import type { RouteResponse, RouteStop } from '../api/client'

const props = defineProps<{
  result: RouteResponse | null
}>()

const mapEl = ref<HTMLElement | null>(null)
const selectedStopId = ref('')
const selectedStop = computed(() => props.result?.route.find((stop) => stop.poi_id === selectedStopId.value) || props.result?.route[0] || null)
let map: L.Map | null = null
let layerGroup: L.LayerGroup | null = null
let markerByPoiId = new Map<string, L.Marker>()

delete (L.Icon.Default.prototype as unknown as { _getIconUrl?: unknown })._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow
})

onMounted(() => {
  if (!mapEl.value) return
  map = L.map(mapEl.value, {
    zoomControl: false,
    attributionControl: false
  }).setView([31.2304, 121.4737], 11)
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19
  }).addTo(map)
  L.control.zoom({ position: 'bottomright' }).addTo(map)
  layerGroup = L.layerGroup().addTo(map)
  renderRoute()
})

watch(
  () => props.result,
  () => {
    const route = props.result?.route || []
    if (!route.find((stop) => stop.poi_id === selectedStopId.value)) {
      selectedStopId.value = route[0]?.poi_id || ''
    }
    renderRoute()
  },
  { deep: true }
)

function renderRoute() {
  if (!map || !layerGroup) return
  layerGroup.clearLayers()
  markerByPoiId = new Map()

  const result = props.result
  if (!result || !result.route.length) {
    return
  }

  const points = result.polyline.map((point) => [point.lat, point.lng] as [number, number])
  L.polyline(points, {
    color: '#0f766e',
    weight: 5,
    opacity: 0.88,
    lineCap: 'round'
  }).addTo(layerGroup)

  result.route.forEach((stop, index) => {
    const marker = L.marker([stop.location.lat, stop.location.lng])
    marker.bindPopup(
      `<strong>${index + 1}. ${stop.name}</strong><br />${stop.district || ''}${stop.sub_area ? ' · ' + stop.sub_area : ''}<br />${stop.address || ''}<br />${stop.arrival_time} · 建议预留 ${stop.estimated_spend_rmb ?? stop.avg_price_rmb} 元`
    )
    marker.on('click', () => {
      selectedStopId.value = stop.poi_id
    })
    marker.addTo(layerGroup as L.LayerGroup)
    markerByPoiId.set(stop.poi_id, marker)
  })
  fitRoute()
}

function fitRoute() {
  if (!map || !props.result?.polyline.length) return
  const bounds = L.latLngBounds(props.result.polyline.map((point) => [point.lat, point.lng] as [number, number]))
  map.fitBounds(bounds, { padding: [64, 64], maxZoom: 14 })
}

function focusStop(poiId: string) {
  const stop = props.result?.route.find((item) => item.poi_id === poiId)
  const marker = markerByPoiId.get(poiId)
  if (stop && map) {
    map.flyTo([stop.location.lat, stop.location.lng], 15, { duration: 0.45 })
  }
  if (marker) {
    marker.openPopup()
  }
  selectedStopId.value = poiId
}

function detailIntro(stop: RouteStop) {
  const highlights = stop.highlights.slice(0, 3).join('、')
  const tags = stop.tags.slice(0, 4).join('、')
  const parts = [stop.sub_category ? `${stop.sub_category}方向` : `${stop.category}方向`]
  if (highlights) parts.push(`亮点有 ${highlights}`)
  if (tags) parts.push(`常见标签包括 ${tags}`)
  return parts.join('，') + '。'
}
</script>
