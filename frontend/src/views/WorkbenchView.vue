<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button
          v-if="!meta.hideCreate"
          class="btn primary"
          data-testid="open-create"
          type="button"
          @click="openCreate"
        >
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <template v-for="action in availableCrossActions(row)" :key="`cross-${action}`">
              <button
                class="link"
                type="button"
                :data-testid="`cross-${row.id}-${action}`"
                @click="runCrossAction(action, row)"
              >
                {{ action }}
              </button>
            </template>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showCrossModal" class="modal-backdrop" data-testid="cross-modal">
      <form class="modal" @submit.prevent="submitCrossAction">
        <h3>{{ crossActionName }} · {{ crossRow?.[crossLabelField] ?? crossRow?.id }}</h3>
        <p v-if="crossActionName === '起飞确认'" class="page-desc">
          按计划时刻引用该航班已办结的起飞核验单办理确认；尚未办结时请先到起飞签派核验台办理。
        </p>
        <template v-if="crossActionName === '起飞确认'">
          <label class="create-field">
            <span>航班号</span>
            <input v-model="crossForm.flight_no" data-testid="cross-flight-no" required />
          </label>
          <label class="create-field">
            <span>计划时刻（同号多班时填写）</span>
            <input v-model="crossForm.schedule" data-testid="cross-schedule" placeholder="例：2026-09-05 08:30" />
          </label>
          <label class="create-field">
            <span>办理席位</span>
            <input v-model="crossForm.confirmer" data-testid="cross-confirmer" placeholder="航线预警席位" />
          </label>
        </template>
        <template v-if="crossActionName === '升级预警'">
          <p class="page-desc">
            升级后预警仍会送达同航段同时段的其他待核航班，并对办理中的起飞核验单登记冲突。
          </p>
          <label class="create-field">
            <span>升级后预警等级</span>
            <select v-model="crossForm.new_level" data-testid="cross-new-level" required>
              <option disabled value="">请选择等级</option>
              <option v-for="level in alertLevels" :key="level" :value="level">{{ level }}</option>
            </select>
          </label>
        </template>
        <p v-if="crossMessage" class="error-text" data-testid="cross-message">{{ crossMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCrossModal = false">取消</button>
          <RouterLink v-if="crossActionName === '起飞确认'" class="btn ghost" to="/takeoff_check">
            去起飞核验台
          </RouterLink>
          <button class="btn primary" data-testid="cross-submit" type="submit" :disabled="crossBusy">
            {{ crossBusy ? '提交中…' : '确认办理' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  createEntry,
  downloadEntries,
  escalateRouteAlert,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  takeoffConfirmFromAlert,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const router = useRouter()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const showCrossModal = ref(false)
const crossBusy = ref(false)
const crossActionName = ref('')
const crossRow = ref<EntryRow | null>(null)
const crossMessage = ref('')
const crossForm = ref({ flight_no: '', schedule: '', confirmer: '', new_level: '' })
const crossLabelField = computed(() => (meta.key === 'route_alert' ? '预警编号' : '航班号'))
const alertLevels = ['黄色', '橙色', '红色']
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  // 航线预警升级走跨模块接口，以便通知其他待核航班并登记核验冲突
  if (meta.key === 'route_alert' && action === '升级预警') {
    openCrossModal(action, row, { new_level: '' })
    return
  }
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

function availableCrossActions(row: EntryRow): string[] {
  const actions = meta.crossActions ?? []
  if (meta.key === 'flight_briefing') {
    return row.status === '待签收' ? actions : []
  }
  if (meta.key === 'route_alert') {
    return row.status === '已发布' ? actions : []
  }
  return actions
}

function openCrossModal(action: string, row: EntryRow, defaults: Record<string, string>) {
  crossActionName.value = action
  crossRow.value = row
  crossMessage.value = ''
  crossForm.value = { flight_no: '', schedule: '', confirmer: '', new_level: '', ...defaults }
  showCrossModal.value = true
}

function runCrossAction(action: string, row: EntryRow) {
  if (action === '起飞核验') {
    void router.push({ path: '/takeoff_check', query: { briefing: String(row.id) } })
    return
  }
  if (action === '起飞确认') {
    openCrossModal(action, row, {})
  }
}

async function submitCrossAction() {
  if (!crossRow.value) return
  crossBusy.value = true
  crossMessage.value = ''
  try {
    if (crossActionName.value === '起飞确认') {
      const result = await takeoffConfirmFromAlert({
        alertId: Number(crossRow.value.id),
        flight_no: crossForm.value.flight_no.trim(),
        schedule: crossForm.value.schedule.trim(),
        confirmer: crossForm.value.confirmer.trim(),
      })
      crossMessage.value = result.message
      if (result.ok) {
        showCrossModal.value = false
        await reload()
      }
    } else if (crossActionName.value === '升级预警') {
      if (!crossForm.value.new_level) {
        crossMessage.value = '请选择升级后预警等级'
        crossBusy.value = false
        return
      }
      const result = await escalateRouteAlert(Number(crossRow.value.id), crossForm.value.new_level)
      if (!result.ok) throw new Error(result.detail ?? '预警升级失败')
      crossMessage.value = '预警已升级，并已通知其他待核航班'
      showCrossModal.value = false
      await reload()
    }
  } catch (error) {
    crossMessage.value = error instanceof Error ? error.message : '跨模块办理失败'
  } finally {
    crossBusy.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
