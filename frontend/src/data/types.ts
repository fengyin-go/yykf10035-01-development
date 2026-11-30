/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
  crossActions?: string[]
  hideCreate?: boolean
}

export type AlertSnapshot = {
  预警编号?: string
  航线编号?: string
  影响航段?: string
  预警类型?: string
  预警等级?: string
  生效时间?: string
  预计解除?: string
  数据版本?: number
  快照时间?: string
  排除原因?: string
  [field: string]: string | number | undefined
}

export type ScopeReview = {
  briefing_id: number
  航班号: string
  起降机场: string
  计划时刻: string
  eligible_alerts: AlertSnapshot[]
  excluded_alerts: AlertSnapshot[]
}

export type TakeoffCheckRow = EntryRow & {
  核验单编号: string
  简报ID: number
  核验轮次: string
  核验结果: string
  scope_review?: ScopeReview
  opening_snapshot?: { briefing: EntryRow; alerts: AlertSnapshot[] } | null
  closing_snapshot?: { briefing: EntryRow; alerts: AlertSnapshot[] } | null
  conflicts?: string[]
  confirmation?: Record<string, unknown> | null
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
