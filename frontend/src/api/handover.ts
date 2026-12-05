/** 装车交接·分箱签收专用接口；签收遇到 504 时持原参数自动重试，服务端保证同箱只认一次。 */
import { request } from './client'

export type HandoverBox = {
  箱号: string
  藏品编号: string
  藏品名称: string
  分件归还号: string
  箱序: string
  状态: string
  签收入口: string | null
  交接依据: string | null
  签收班次: string | null
  收件位置: string | null
  签收人: string | null
  签收时间: string | null
  原车车次: string
  原车承运人: string
  现车次: string
  换车记录: Record<string, string>[]
  保管链: { 节点: string; 责任方: string; 依据?: string; 位置?: string; 细节?: string; 时间: string }[]
}

export type ArtifactComplete = {
  藏品编号: string
  藏品名称: string
  箱号: string[]
  已收箱: string[]
  缺箱: string[]
  分件归还号: string[]
  齐套: boolean
  可办外借归还: boolean
}

export type HandoverDetail = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  清单编号: string
  车次号: string
  运单号: string
  承运人: string
  承运单位: string
  装车日期: string
  交接批次: string
  纸质签返状态: string
  备注说明: string
  boxes: HandoverBox[]
  缺件登记: Record<string, unknown>[]
  logs: { 时间: string; 动作: string; 操作人: string; 细节: string }[]
  藏品齐套: ArtifactComplete[]
  summary: Record<string, number | string | boolean>
}

export type HandoverSummary = {
  id: number
  清单编号: string
  车次号: string
  运单号: string
  承运人: string
  装车日期: string
  交接批次: string
  纸质签返状态: string
  status: string
  pending: boolean
  abnormal: boolean
  箱总数: number
  已签收: number
  缺件: number
  待签收: number
}

export type SignPayload = {
  box_codes: string[]
  missing_codes: string[]
  entry_channel: string
  handover_basis: string
  team: string
  location: string
  operator: string
  simulate_timeout?: boolean
}

export type SignResult = {
  ok: boolean
  message: string
  timeout?: boolean
  entry?: HandoverDetail
}

export type ActionResult = { ok: boolean; message: string; entry?: HandoverDetail }

export async function listHandovers(): Promise<HandoverSummary[]> {
  const response = await request('/api/loading_handover')
  if (!response.ok) throw new Error('装车交接清单读取失败')
  const data = (await response.json()) as { items: HandoverSummary[] }
  return data.items
}

export async function getHandover(id: number): Promise<HandoverDetail> {
  const response = await request(`/api/loading_handover/${id}`)
  if (!response.ok) throw new Error('交接清单详情读取失败')
  return (await response.json()) as HandoverDetail
}

async function postJson(path: string, body: unknown): Promise<Response> {
  return request(path, { method: 'POST', body: JSON.stringify(body) })
}

/**
 * 分箱签收：首次请求若返回 504（收件已落库但响应超时），
 * 自动持完全相同的参数重试；服务端幂等保证重复扫描不会产生第二次有效收件。
 */
export async function signBoxes(id: number, payload: SignPayload): Promise<SignResult> {
  let response = await postJson(`/api/loading_handover/${id}/sign`, payload)
  if (response.status === 504) {
    const timeoutPayload = (await response.json()) as SignResult
    response = await postJson(`/api/loading_handover/${id}/sign`, payload)
    const retried = (await response.json()) as SignResult
    return {
      ...retried,
      message: `首次响应超时（收件已落库），自动重试结果：${retried.message}`,
      timeout: timeoutPayload.timeout,
    }
  }
  if (!response.ok) {
    const detail = (await response.json()) as { detail?: string }
    throw new Error(detail.detail ?? '分箱签收失败')
  }
  return (await response.json()) as SignResult
}

export type TransferPayload = {
  box_codes: string[]
  new_trip_no: string
  new_waybill_no: string
  new_carrier: string
  team: string
  location: string
  operator: string
  remark?: string
}

export async function transferTrip(id: number, payload: TransferPayload): Promise<ActionResult> {
  const response = await postJson(`/api/loading_handover/${id}/transfer`, payload)
  if (!response.ok) {
    const detail = (await response.json()) as { detail?: string }
    throw new Error(detail.detail ?? '换车登记失败')
  }
  return (await response.json()) as ActionResult
}

export type BoxTrace = {
  箱号: string
  分件归还号: string
  藏品编号: string
  藏品名称: string
  原车车次: string
  原车承运人: string
  现车次: string
  当前状态: string
  签收入口: string | null
  交接依据: string | null
  签收班次: string | null
  收件位置: string | null
  签收时间: string | null
  同藏品箱号: string[]
  未齐套箱号: string[]
  换车记录: Record<string, string>[]
  保管链: HandoverBox['保管链']
  后续操作: string[]
}

export async function traceBox(id: number, boxCode: string): Promise<BoxTrace> {
  const response = await request(`/api/loading_handover/${id}/trace/${encodeURIComponent(boxCode)}`)
  if (!response.ok) throw new Error('箱件追溯查询失败')
  return (await response.json()) as BoxTrace
}
