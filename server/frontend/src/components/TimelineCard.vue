<template>
  <section class="timeline-shell" v-if="result">
    <div class="timeline-head">
      <div>
        <p class="eyebrow">Itinerary</p>
        <h2>{{ result.intent.start_time }} 出发 · {{ result.intent.travel_pace }}</h2>
      </div>
      <div class="timeline-metrics">
        <span><Clock3 :size="15" />{{ result.total_time_min }} 分钟</span>
        <span><WalletCards :size="15" />{{ result.total_cost_rmb }} 元</span>
      </div>
    </div>

    <TransitionGroup name="stop" tag="div" class="timeline-list">
      <article v-for="(stop, index) in result.route" :key="stop.poi_id" class="stop-card">
        <div class="stop-index">{{ index + 1 }}</div>
        <div class="stop-main">
          <div class="stop-title">
            <h3>{{ stop.name }}</h3>
            <span>{{ stop.district || stop.category }}</span>
          </div>
          <div class="stop-meta">
            <span><Clock3 :size="14" />{{ stop.arrival_time }} · 停留 {{ stop.stay_minutes }} 分钟</span>
            <span><MapPin :size="14" />{{ stop.distance_km_from_previous }} km · {{ stop.travel_minutes_from_previous }} 分钟</span>
            <span><WalletCards :size="14" />建议预留 {{ stop.estimated_spend_rmb ?? stop.avg_price_rmb }} 元</span>
          </div>
          <p>{{ stop.address || stop.reason }}</p>
          <p>{{ stop.reason }}</p>
          <blockquote v-if="stop.review_highlight">{{ stop.review_highlight }}</blockquote>
          <div class="tag-row">
            <span v-for="tag in stop.tags.slice(0, 4)" :key="tag">{{ tag }}</span>
          </div>
        </div>
      </article>
    </TransitionGroup>
  </section>
</template>

<script setup lang="ts">
import { Clock3, MapPin, WalletCards } from 'lucide-vue-next'
import type { RouteResponse } from '../api/client'

defineProps<{
  result: RouteResponse | null
}>()
</script>
