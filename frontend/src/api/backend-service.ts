import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 起飞签派核验台 ----

export async function getTakeoffScope(briefingId: number): Promise<{
  ok: boolean
  scope: import('@/data/types').ScopeReview
  checks: import('@/data/types').TakeoffCheckRow[]
}> {
  const response = await request(`/api/cross/takeoff-check/briefing/${briefingId}/scope`)
  if (!response.ok) throw new Error('核验资格读取失败')
  return await response.json()
}

export async function openTakeoffRound(
  briefingId: number,
  dispatcher: string,
): Promise<ActionResult> {
  const response = await request('/api/cross/takeoff-check/open', {
    method: 'POST',
    body: JSON.stringify({ briefing_id: briefingId, dispatcher }),
  })
  return await response.json()
}

export async function submitTakeoffRound(payload: {
  briefing_id: number
  round_token: string
  result: string
  dispatcher?: string
  remark?: string
}): Promise<ActionResult> {
  const response = await request('/api/cross/takeoff-check/submit', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function takeoffConfirmFromAlert(payload: {
  alertId: number
  flight_no: string
  schedule?: string
  confirmer?: string
}): Promise<ActionResult> {
  const response = await request(`/api/cross/route-alert/${payload.alertId}/takeoff-confirm`, {
    method: 'POST',
    body: JSON.stringify({
      flight_no: payload.flight_no,
      schedule: payload.schedule,
      confirmer: payload.confirmer,
    }),
  })
  return await response.json()
}

export async function escalateRouteAlert(
  alertId: number,
  newLevel: string,
): Promise<{ ok: boolean; data?: Record<string, unknown>; detail?: string }> {
  const response = await request(`/api/cross/route-alert/${alertId}/escalate`, {
    method: 'POST',
    body: JSON.stringify({ new_level: newLevel }),
  })
  return await response.json()
}
