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

// ============================================================================
// 清洁回访：低分评价受理、旧单转入、来源查看、补做、完工、结清、转交
// ============================================================================

async function postBusiness(path: string, params: Record<string, string | number>): Promise<ActionResult> {
  const query = new URLSearchParams(
    Object.entries(params).map(([key, value]) => [key, String(value)]),
  ).toString()
  const response = await request(`/api/business/${path}?${query}`, { method: 'POST' })
  return await response.json()
}

export function acceptCleanFollow(evalId: number, operator: string): Promise<ActionResult> {
  return postBusiness('clean-follow/accept-eval', { eval_id: evalId, operator })
}

export function transferLegacyClean(cleanCode: string, operator: string): Promise<ActionResult> {
  return postBusiness('clean-follow/transfer-legacy', { clean_code: cleanCode, operator })
}

export function scheduleRework(followId: number, operator: string): Promise<ActionResult> {
  return postBusiness(`clean-follow/${followId}/rework`, { operator })
}

export function completeRework(reworkId: number): Promise<ActionResult> {
  return postBusiness(`clean-follow/rework/${reworkId}/complete`, {})
}

export function closeCleanFollow(followId: number, operator: string): Promise<ActionResult> {
  return postBusiness(`clean-follow/${followId}/close`, { operator })
}

export function handoverCleanFollow(
  followId: number,
  nextOwner: string,
  note: string,
): Promise<ActionResult> {
  return postBusiness(`clean-follow/${followId}/handover`, { next_owner: nextOwner, note })
}

export async function viewFollowSource(followId: number): Promise<Record<string, unknown>> {
  const response = await request(`/api/business/clean-follow/${followId}/source`)
  if (!response.ok) throw new Error('回访来源读取失败')
  return await response.json()
}
