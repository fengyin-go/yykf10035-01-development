<template>
  <section class="page" data-module="takeoff_check">
    <header class="page-head">
      <div>
        <h2>起飞签派核验台</h2>
        <p class="page-desc">
          核对本航班登记起降机场对应的影响航段与计划时刻后办理起飞核验；核验单冻结办理时的简报与预警版本，
          办结后由航线预警席位按计划时刻办理起飞确认。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/flight_briefing" data-testid="back-to-briefing">
          返回航班简报
        </RouterLink>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">核验单总数</span>
        <strong class="stat-value">{{ checks.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">核验中</span>
        <strong class="stat-value">{{ openChecks.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已办结/已确认</span>
        <strong class="stat-value">{{ finalizedChecks.length }}</strong>
      </article>
    </div>

    <h3>待核验航班简报</h3>
    <table class="data-table" data-testid="briefing-table">
      <thead>
        <tr>
          <th>航班号</th>
          <th>起降机场（核验航段）</th>
          <th>计划时刻</th>
          <th>运行建议</th>
          <th>当前状态</th>
          <th>核验办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in pendingBriefings" :key="String(row.id)" :data-testid="`briefing-row-${row.id}`">
          <td>{{ row['航班号'] }}</td>
          <td>{{ row['起降机场'] }}</td>
          <td>{{ row['计划时刻'] }}</td>
          <td>{{ row['运行建议'] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              :data-testid="`open-desk-${row.id}`"
              @click="openDesk(Number(row.id))"
            >
              进入核验台
            </button>
          </td>
        </tr>
        <tr v-if="!pendingBriefings.length">
          <td colspan="6" class="empty-state">暂无待签收的航班简报</td>
        </tr>
      </tbody>
    </table>

    <h3 style="margin-top: 20px">起飞核验单</h3>
    <table class="data-table" data-testid="check-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in checks"
          :key="String(row.id)"
          :data-testid="`check-row-${row.id}`"
          :data-status="String(row.status)"
        >
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button class="link" type="button" @click="reviewCheck(row)">回查依据</button>
            <RouterLink class="link" :to="`/flight_briefing`">回原简报继续核验</RouterLink>
          </td>
        </tr>
        <tr v-if="!checks.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无起飞核验单，从上方待核验简报开启一轮核验
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="deskBriefing" class="modal-backdrop" data-testid="desk-modal">
      <form class="modal desk-modal" @submit.prevent="submitCheck">
        <h3>起飞核验 · {{ deskBriefing['航班号'] }}（{{ deskBriefing['计划时刻'] }}）</h3>

        <section class="desk-section">
          <h4>资格核对（仅覆盖登记航段与计划时刻）</h4>
          <p class="desk-line">
            核验航段：<strong>{{ scope?.['起降机场'] }}</strong>
            ｜计划时刻：<strong>{{ scope?.['计划时刻'] }}</strong>
          </p>
          <table class="data-table">
            <thead>
              <tr><th>预警编号</th><th>影响航段</th><th>预警类型</th><th>预警等级</th><th>生效时段</th><th>版本</th></tr>
            </thead>
            <tbody>
              <tr v-for="alert in scope?.eligible_alerts ?? []" :key="String(alert['预警编号'])" data-testid="eligible-alert">
                <td>{{ alert['预警编号'] }}</td>
                <td>{{ alert['影响航段'] }}</td>
                <td>{{ alert['预警类型'] }}</td>
                <td>{{ alert['预警等级'] }}</td>
                <td>{{ alert['生效时间'] }} ~ {{ alert['预计解除'] }}</td>
                <td>v{{ alert['数据版本'] }}</td>
              </tr>
              <tr v-if="!(scope?.eligible_alerts.length)">
                <td colspan="6" class="empty-state">资格范围内暂无生效预警</td>
              </tr>
            </tbody>
          </table>
          <details v-if="scope?.excluded_alerts.length">
            <summary>不纳入本次核验依据的预警（{{ scope?.excluded_alerts.length }} 条）</summary>
            <ul class="exclude-list">
              <li v-for="alert in scope?.excluded_alerts" :key="String(alert['预警编号'])">
                {{ alert['预警编号'] }}（{{ alert['航线编号'] }}）— {{ alert['排除原因'] }}
              </li>
            </ul>
          </details>
        </section>

        <section v-if="activeCheck" class="desk-section">
          <h4>核验单 {{ activeCheck['核验单编号'] }}</h4>
          <p class="desk-line">
            核验轮次：<code>{{ activeCheck['核验轮次'] }}</code>
            ｜简报版本：v{{ activeCheck['简报版本'] }}
            ｜状态：{{ activeCheck.status }}
          </p>
          <div v-if="activeCheck.conflicts?.length" class="conflict-box" data-testid="conflict-box">
            <strong>办理冲突：</strong>
            <ul>
              <li v-for="(note, idx) in activeCheck.conflicts" :key="idx">{{ note }}</li>
            </ul>
          </div>
          <div v-if="activeCheck.status !== '核验中'" class="frozen-box">
            <p>该核验单已办结，冻结版本如下，仅可回查：</p>
            <ul>
              <li>
                办结简报版本：v{{ activeCheck.closing_snapshot?.briefing?.['数据版本'] }}
                （开启时 v{{ activeCheck.opening_snapshot?.briefing?.['数据版本'] }}）
              </li>
              <li v-for="alert in activeCheck.closing_snapshot?.alerts ?? []" :key="String(alert['预警编号'])">
                预警 {{ alert['预警编号'] }} {{ alert['预警等级'] }} · v{{ alert['数据版本'] }}
              </li>
            </ul>
            <p v-if="activeCheck.confirmation">
              航线预警已于 {{ confirmationTime }} 完成起飞确认（{{ confirmationAlert }} v{{ confirmationAlertVersion }}）
            </p>
          </div>
        </section>

        <section v-if="canSubmit" class="desk-section">
          <h4>办理结果</h4>
          <label class="create-field">
            <span>核验人员</span>
            <input v-model="dispatcher" data-testid="desk-dispatcher" placeholder="值班签派员" />
          </label>
          <label class="create-field">
            <span>实际确认结果</span>
            <select v-model="result" data-testid="desk-result">
              <option disabled value="">请选择核验结果</option>
              <option v-for="item in resultOptions" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
          <label class="create-field">
            <span>备注说明</span>
            <input v-model="remark" data-testid="desk-remark" placeholder="可记录冲突处置说明" />
          </label>
        </section>

        <p v-if="deskMessage" class="error-text" data-testid="desk-message">{{ deskMessage }}</p>

        <div class="page-actions">
          <button class="btn" type="button" @click="closeDesk">关闭</button>
          <RouterLink class="btn ghost" to="/flight_briefing">回原简报继续核验</RouterLink>
          <button
            v-if="canSubmit"
            class="btn primary"
            data-testid="desk-submit"
            type="submit"
            :disabled="submitting"
          >
            {{ submitting ? '提交中…' : '保存核验结果并办结' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="reviewing" class="modal-backdrop" data-testid="review-modal">
      <div class="modal">
        <h3>核验依据回查 · {{ reviewing['核验单编号'] }}</h3>
        <p class="desk-line">
          航班 {{ reviewing['航班号'] }} ｜航段 {{ reviewing['起降机场'] }} ｜时段 {{ reviewing['计划时刻'] }}
          ｜结果 {{ reviewing['核验结果'] }} ｜状态 {{ reviewing.status }}
        </p>
        <div class="frozen-box">
          <h4>开启轮次快照</h4>
          <p>简报 v{{ reviewing.opening_snapshot?.briefing?.['数据版本'] }}：{{ openingBriefingText }}</p>
          <ul>
            <li v-for="alert in reviewing.opening_snapshot?.alerts ?? []" :key="`o-${String(alert['预警编号'])}`">
              {{ alert['预警编号'] }} {{ alert['预警类型'] }} {{ alert['预警等级'] }} · v{{ alert['数据版本'] }}
              （{{ alert['生效时间'] }} ~ {{ alert['预计解除'] }}）
            </li>
          </ul>
          <h4>办结快照</h4>
          <template v-if="reviewing.closing_snapshot">
            <p>简报 v{{ reviewing.closing_snapshot.briefing?.['数据版本'] }}：{{ closingBriefingText }}</p>
            <ul>
              <li v-for="alert in reviewing.closing_snapshot.alerts ?? []" :key="`c-${String(alert['预警编号'])}`">
                {{ alert['预警编号'] }} {{ alert['预警类型'] }} {{ alert['预警等级'] }} · v{{ alert['数据版本'] }}
              </li>
            </ul>
          </template>
          <p v-else class="empty-state">尚未办结，暂无办结快照</p>
          <p v-if="reviewing.confirmation">
            起飞确认：{{ confirmationText }}
          </p>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="reviewing = null">关闭回查</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ checks.length }} 份起飞核验单</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  getTakeoffScope,
  listEntries,
  moduleMeta,
  openTakeoffRound,
  submitTakeoffRound,
} from '@/api/backend-service'
import type {
  AlertSnapshot,
  EntryRow,
  ScopeReview,
  TakeoffCheckRow,
} from '@/data/types'

const meta = moduleMeta('takeoff_check')
const route = useRoute()
const pendingBriefings = ref<EntryRow[]>([])
const checks = ref<TakeoffCheckRow[]>([])
const errorMessage = ref('')

const deskBriefing = ref<EntryRow | null>(null)
const scope = ref<ScopeReview | null>(null)
const activeCheck = ref<TakeoffCheckRow | null>(null)
const dispatcher = ref('')
const result = ref('')
const remark = ref('')
const submitting = ref(false)
const deskMessage = ref('')
const reviewing = ref<TakeoffCheckRow | null>(null)
const resultOptions = ['准予起飞', '暂缓起飞', '退回补充']

const openChecks = computed(() => checks.value.filter((row) => row.status === '核验中'))
const finalizedChecks = computed(() =>
  checks.value.filter((row) => row.status === '已办结' || row.status === '已确认'),
)
const canSubmit = computed(() => activeCheck.value?.status === '核验中')

const confirmationTime = computed(() => String(activeCheck.value?.confirmation?.['确认时间'] ?? ''))
const confirmationAlert = computed(() => String(activeCheck.value?.confirmation?.['预警编号'] ?? ''))
const confirmationAlertVersion = computed(() => String(activeCheck.value?.confirmation?.['预警版本'] ?? ''))
const confirmationText = computed(() => JSON.stringify(reviewing.value?.confirmation ?? {}))

function snapshotBriefingText(snapshot: TakeoffCheckRow['opening_snapshot']): string {
  const briefing = snapshot?.briefing
  if (!briefing) return '—'
  return `${briefing['气象摘要'] ?? ''} / ${briefing['运行建议'] ?? ''}`
}
const openingBriefingText = computed(() => snapshotBriefingText(reviewing.value?.opening_snapshot))
const closingBriefingText = computed(() => snapshotBriefingText(reviewing.value?.closing_snapshot))

async function reload() {
  errorMessage.value = ''
  try {
    const [briefingPage, checkPage] = await Promise.all([
      listEntries('flight_briefing', { 简报状态: '待签收' }),
      listEntries('takeoff_check'),
    ])
    pendingBriefings.value = briefingPage.items.filter((row) => row.status === '待签收')
    checks.value = checkPage.items as TakeoffCheckRow[]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核验台数据读取失败'
  }
}

async function openDesk(briefingId: number) {
  errorMessage.value = ''
  deskMessage.value = ''
  result.value = ''
  remark.value = ''
  try {
    const scopePayload = await getTakeoffScope(briefingId)
    scope.value = scopePayload.scope
    deskBriefing.value = pendingBriefings.value.find((row) => Number(row.id) === briefingId) ?? null
    const opened = scopePayload.checks.find((row) => row.status === '核验中') ?? null
    if (opened) {
      activeCheck.value = opened
      dispatcher.value = String(opened['核验人员'] ?? '')
    } else {
      const response = await openTakeoffRound(briefingId, dispatcher.value)
      if (!response.ok || !response.entry) {
        deskMessage.value = response.message
        activeCheck.value = scopePayload.checks[0] ?? null
      } else {
        activeCheck.value = response.entry as TakeoffCheckRow
        deskMessage.value = response.message
      }
    }
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '开启核验轮次失败'
  }
}

async function submitCheck() {
  if (!activeCheck.value || !deskBriefing.value) return
  if (!result.value) {
    deskMessage.value = '请选择实际确认结果'
    return
  }
  submitting.value = true
  deskMessage.value = ''
  try {
    const response = await submitTakeoffRound({
      briefing_id: Number(deskBriefing.value.id),
      round_token: String(activeCheck.value['核验轮次']),
      result: result.value,
      dispatcher: dispatcher.value,
      remark: remark.value,
    })
    deskMessage.value = response.message
    if (response.ok && response.entry) {
      activeCheck.value = response.entry as TakeoffCheckRow
      await reload()
    }
  } catch (error) {
    deskMessage.value = error instanceof Error ? error.message : '核验提交失败'
  } finally {
    submitting.value = false
  }
}

function closeDesk() {
  deskBriefing.value = null
  activeCheck.value = null
  scope.value = null
  deskMessage.value = ''
}

function reviewCheck(row: TakeoffCheckRow) {
  reviewing.value = row
}

onMounted(async () => {
  await reload()
  const briefingQuery = route.query.briefing
  const briefingId = Array.isArray(briefingQuery) ? briefingQuery[0] : briefingQuery
  if (briefingId && /^\d+$/.test(String(briefingId))) {
    await openDesk(Number(briefingId))
  }
})
</script>

<style scoped>
.desk-modal { width: min(760px, 100%); }
.desk-section { border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 12px; }
.desk-section h4 { margin: 0 0 8px; }
.desk-line { font-size: 13px; color: var(--muted); }
.conflict-box { background: #fff7ed; border: 1px solid #fdba74; border-radius: 6px; padding: 8px 12px; font-size: 13px; }
.frozen-box { background: #f8fafc; border: 1px solid var(--border); border-radius: 6px; padding: 10px 12px; font-size: 13px; }
.exclude-list { font-size: 12px; color: var(--muted); }
h3 { font-size: 15px; }
</style>
