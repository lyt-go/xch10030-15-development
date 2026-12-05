<template>
  <section class="page" data-module="loading_handover">
    <header class="page-head">
      <div>
        <h2>装车交接 · 分箱签收</h2>
        <p class="page-desc">
          整车交还时按箱记录签收结果：一批收回多件并标出缺件；同箱两个入口扫描只认一次，
          换车后首车承运人、箱号与唯一分件归还号全程可追溯，藏品齐套才结清外借归还。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reload">刷新清单</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="infoMessage" class="info-text" role="status">{{ infoMessage }}</p>

    <template v-if="detail">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">箱总数</span>
          <strong class="stat-value">{{ boxes.length }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已签收</span>
          <strong class="stat-value text-ok">{{ countByStatus('已签收') }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">缺件（挂单待补）</span>
          <strong class="stat-value text-bad">{{ countByStatus('缺件') }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">待签收</span>
          <strong class="stat-value text-muted">{{ countByStatus('待签收') }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">清单状态</span>
          <strong class="stat-value">{{ detail.status }}</strong>
        </article>
      </div>

      <!-- 清单抬头 -->
      <div class="panel">
        <h3>装车交接清单 {{ detail.清单编号 }}</h3>
        <dl class="meta-grid">
          <dt>车次号</dt><dd>{{ detail.车次号 }}</dd>
          <dt>初次运单号</dt><dd>{{ detail.运单号 }}</dd>
          <dt>首车承运人</dt><dd>{{ detail.承运人 }}</dd>
          <dt>承运单位</dt><dd>{{ detail.承运单位 }}</dd>
          <dt>装车日期</dt><dd>{{ detail.装车日期 }}</dd>
          <dt>交接批次</dt><dd>{{ detail.交接批次 }}</dd>
          <dt>纸质签返件</dt><dd>
            <span :class="['badge', detail.纸质签返状态 === '签返件迟到' ? 'badge-warn' : 'badge-ok']">
              {{ detail.纸质签返状态 }}
            </span>
          </dd>
        </dl>
      </div>

      <!-- 藏品齐套：外借归还消费依据 -->
      <div class="panel">
        <h3>藏品齐套与外借归还</h3>
        <p class="page-desc">一件藏品所需的箱全部收齐才可办外借归还，缺箱藏品继续留在交接清单上。</p>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr>
              <th>藏品编号</th><th>所需箱</th><th>已收箱</th><th>缺箱</th>
              <th>分件归还号</th><th>齐套</th><th>外借归还</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="g in detail.藏品齐套" :key="g.藏品编号" :data-testid="`complete-${g.藏品编号}`">
              <td>{{ g.藏品编号 }}（{{ g.藏品名称 }}）</td>
              <td>{{ g.箱号.join('、') }}</td>
              <td class="text-ok">{{ g.已收箱.join('、') || '—' }}</td>
              <td :class="g.缺箱.length ? 'text-bad' : ''">{{ g.缺箱.join('、') || '无' }}</td>
              <td>{{ g.分件归还号.join('、') }}</td>
              <td><span :class="['badge', g.齐套 ? 'badge-ok' : 'badge-warn']">{{ g.齐套 ? '已齐套' : '未齐套' }}</span></td>
              <td><span :class="['badge', g.可办外借归还 ? 'badge-ok' : 'badge-gray']">
                {{ g.可办外借归还 ? '可结清/已结清' : '挂单等待' }}
              </span></td>
            </tr>
          </tbody>
        </table></div>
      </div>

      <!-- 分箱签收表单：两个交接入口 -->
      <div class="panel">
        <h3>分箱签收（两个交接入口共用，同箱重复扫描只认一次）</h3>
        <form class="analysis-form" @submit.prevent="submitSign">
          <label>交接入口
            <select v-model="signForm.entry_channel" data-testid="sign-channel" @change="applyChannelPreset">
              <option>初次运单签收</option>
              <option>换车重签</option>
            </select>
          </label>
          <label>交接依据（运单/重签单号）
            <input v-model="signForm.handover_basis" data-testid="sign-basis" placeholder="如 初次运单 WB-2026-0001" />
          </label>
          <label>库房班次
            <input v-model="signForm.team" data-testid="sign-team" />
          </label>
          <label>收件位置
            <input v-model="signForm.location" data-testid="sign-location" />
          </label>
          <label>签收人
            <input v-model="signForm.operator" data-testid="sign-operator" />
          </label>
          <label class="grow">本次扫描箱号（逗号分隔，一批多件）
            <input v-model="boxInput" data-testid="sign-boxes" placeholder="如 BOX-A,BOX-C" />
          </label>
          <label class="grow">缺件箱号（逗号分隔，标出缺件并挂单）
            <input v-model="missingInput" data-testid="sign-missing" placeholder="如 BOX-B" />
          </label>
          <label class="check-line">
            <input v-model="signForm.simulate_timeout" type="checkbox" data-testid="sign-timeout" />
            模拟收件响应超时（验证自动重试与幂等）
          </label>
          <button class="btn primary" data-testid="submit-sign" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '提交分箱签收' }}
          </button>
        </form>
      </div>

      <!-- 箱件明细 -->
      <div class="panel">
        <h3>箱件明细与保管责任</h3>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr>
              <th>箱号</th><th>分件归还号</th><th>藏品</th><th>原车车次 / 承运人</th>
              <th>现车次</th><th>状态</th><th>有效签收入口</th><th>签收班次/位置</th><th>签收时间</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="box in boxes" :key="box.箱号" :data-testid="`box-row-${box.箱号}`" :data-status="box.状态">
              <td><strong>{{ box.箱号 }}</strong></td>
              <td>{{ box.分件归还号 }}</td>
              <td>{{ box.藏品编号 }}<br /><span class="text-muted">{{ box.藏品名称 }}</span></td>
              <td>{{ box.原车车次 }}<br /><span class="text-muted">{{ box.原车承运人 }}</span></td>
              <td>
                {{ box.现车次 }}
                <span v-if="box.现车次 !== box.原车车次" class="badge badge-warn">已换车</span>
              </td>
              <td><span :class="['badge', statusBadge(box.状态)]">{{ box.状态 }}</span></td>
              <td>{{ box.签收入口 ?? '—' }}<br /><span class="text-muted">{{ box.交接依据 ?? '' }}</span></td>
              <td>{{ box.签收班次 ?? '—' }}<br /><span class="text-muted">{{ box.收件位置 ?? '' }}</span></td>
              <td>{{ box.签收时间 ?? '—' }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`trace-${box.箱号}`" @click="openTrace(box.箱号)">
                  追溯
                </button>
                <button
                  class="link"
                  type="button"
                  :data-testid="`transfer-${box.箱号}`"
                  :disabled="box.状态 === '已签收'"
                  :title="box.状态 === '已签收' ? '已有效收件，不能再换车' : ''"
                  @click="openTransfer(box.箱号)"
                >
                  换车
                </button>
              </td>
            </tr>
          </tbody>
        </table></div>
      </div>

      <!-- 操作日志 -->
      <div class="panel">
        <h3>交接操作日志</h3>
        <ul class="log-list" data-testid="handover-logs">
          <li v-for="(log, idx) in detail.logs" :key="idx">
            <span class="text-muted">{{ log.时间 }}</span>
            <strong>{{ log.动作 }}</strong>
            <span>{{ log.细节 }}</span>
            <span class="text-muted">— {{ log.操作人 }}</span>
          </li>
        </ul>
      </div>
    </template>

    <!-- 换车登记弹窗 -->
    <div v-if="showTransfer" class="modal-backdrop" data-testid="transfer-modal">
      <form class="modal" @submit.prevent="submitTransfer">
        <h3>调换运输车次（重签交接）</h3>
        <p class="page-desc">
          换车箱号：<strong>{{ transferForm.box_codes.join('、') }}</strong>；
          原车承运人、箱号与唯一分件归还号保留，按第一次装车清单可追溯。
        </p>
        <label class="create-field"><span>新车次号</span>
          <input v-model="transferForm.new_trip_no" data-testid="transfer-trip" required />
        </label>
        <label class="create-field"><span>重签交接单号 / 新运单号</span>
          <input v-model="transferForm.new_waybill_no" data-testid="transfer-waybill" required />
        </label>
        <label class="create-field"><span>新车次承运人</span>
          <input v-model="transferForm.new_carrier" data-testid="transfer-carrier" required />
        </label>
        <label class="create-field"><span>负责换车的库房班次</span>
          <input v-model="transferForm.team" data-testid="transfer-team" required />
        </label>
        <label class="create-field"><span>收件位置</span>
          <input v-model="transferForm.location" data-testid="transfer-location" required />
        </label>
        <label class="create-field"><span>经办人</span>
          <input v-model="transferForm.operator" data-testid="transfer-operator" required />
        </label>
        <label class="create-field"><span>备注</span>
          <input v-model="transferForm.remark" data-testid="transfer-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showTransfer = false">取消</button>
          <button class="btn primary" data-testid="submit-transfer" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认换车登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 箱件追溯弹窗 -->
    <div v-if="trace" class="modal-backdrop" data-testid="trace-modal">
      <div class="modal modal-wide">
        <h3>箱件追溯 · {{ trace.箱号 }}</h3>
        <dl class="meta-grid">
          <dt>唯一分件归还号</dt><dd><strong>{{ trace.分件归还号 }}</strong></dd>
          <dt>关联藏品</dt><dd>{{ trace.藏品编号 }}（{{ trace.藏品名称 }}）</dd>
          <dt>第一次装车车次</dt><dd>{{ trace.原车车次 }}</dd>
          <dt>当时承运人</dt><dd>{{ trace.原车承运人 }}</dd>
          <dt>现车次</dt><dd>{{ trace.现车次 }}</dd>
          <dt>当前状态</dt><dd>{{ trace.当前状态 }}</dd>
          <dt>有效签收入口</dt><dd>{{ trace.签收入口 ?? '—' }}</dd>
          <dt>交接依据</dt><dd>{{ trace.交接依据 ?? '—' }}</dd>
          <dt>签收班次 / 位置</dt><dd>{{ trace.签收班次 ?? '—' }} / {{ trace.收件位置 ?? '—' }}</dd>
          <dt>签收时间</dt><dd>{{ trace.签收时间 ?? '—' }}</dd>
          <dt>同藏品箱号</dt><dd>{{ trace.同藏品箱号.join('、') || '无' }}</dd>
          <dt>未齐套箱号</dt>
          <dd :class="trace.未齐套箱号.length ? 'text-bad' : 'text-ok'">
            {{ trace.未齐套箱号.join('、') || '已齐套' }}
          </dd>
        </dl>

        <h4>换车记录</h4>
        <ul v-if="trace.换车记录.length" class="log-list">
          <li v-for="(item, idx) in trace.换车记录" :key="idx">
            <span class="text-muted">{{ item.时间 }}</span>
            {{ item.原车车次 }} → {{ item.新车次 }}（{{ item.新承运人 }}，重签 {{ item.新运单号 }}）
            — {{ item.经办班次 }}·{{ item.经办人 }}
          </li>
        </ul>
        <p v-else class="text-muted">未发生换车。</p>

        <h4>保管责任链</h4>
        <ol class="chain-list" data-testid="custody-chain">
          <li v-for="(node, idx) in trace.保管链" :key="idx">
            <strong>{{ node.节点 }}</strong>
            <span>{{ node.责任方 }}</span>
            <span class="text-muted">{{ node.依据 }} {{ node.位置 ? '· ' + node.位置 : '' }}</span>
            <span v-if="node.细节" class="text-muted">{{ node.细节 }}</span>
            <span class="text-muted">{{ node.时间 }}</span>
          </li>
        </ol>

        <h4>未收齐时的后续操作</h4>
        <ul v-if="trace.后续操作.length" class="follow-list">
          <li v-for="(tip, idx) in trace.后续操作" :key="idx">{{ tip }}</li>
        </ul>
        <p v-else class="text-ok">该箱已完成有效收件且藏品齐套，外借归还可结清。</p>

        <div class="page-actions">
          <button class="btn primary" type="button" @click="trace = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  getHandover,
  signBoxes,
  traceBox,
  transferTrip,
} from '@/api/handover'
import type { BoxTrace, HandoverDetail, SignPayload, TransferPayload } from '@/api/handover'

const HANDOVER_ID = 1
const detail = ref<HandoverDetail | null>(null)
const errorMessage = ref('')
const infoMessage = ref('')
const submitting = ref(false)
const boxes = computed(() => detail.value?.boxes ?? [])

const boxInput = ref('')
const missingInput = ref('')
const signForm = ref<SignPayload>({
  box_codes: [],
  missing_codes: [],
  entry_channel: '初次运单签收',
  handover_basis: '初次运单 WB-2026-0001',
  team: '库房一班',
  location: '一号库收件位',
  operator: '赵刚',
  simulate_timeout: false,
})

const CHANNEL_PRESETS: Record<string, Pick<SignPayload, 'handover_basis' | 'team' | 'location' | 'operator'>> = {
  初次运单签收: {
    handover_basis: '初次运单 WB-2026-0001',
    team: '库房一班',
    location: '一号库收件位',
    operator: '赵刚',
  },
  换车重签: {
    handover_basis: '重签交接单 WB-2026-0008',
    team: '库房换车班',
    location: '二号库收件位',
    operator: '钱进',
  },
}

function applyChannelPreset() {
  Object.assign(signForm.value, CHANNEL_PRESETS[signForm.value.entry_channel])
}

function splitCodes(value: string): string[] {
  return value.split(/[，,、\s]+/).map((code) => code.trim()).filter(Boolean)
}

function countByStatus(status: string): number {
  return boxes.value.filter((box) => box.状态 === status).length
}

function statusBadge(status: string): string {
  if (status === '已签收') return 'badge-ok'
  if (status === '缺件') return 'badge-bad'
  return 'badge-gray'
}

async function reload() {
  errorMessage.value = ''
  try {
    detail.value = await getHandover(HANDOVER_ID)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交接清单读取失败'
  }
}

async function submitSign() {
  errorMessage.value = ''
  infoMessage.value = ''
  const payload: SignPayload = {
    ...signForm.value,
    box_codes: splitCodes(boxInput.value),
    missing_codes: splitCodes(missingInput.value),
  }
  if (!payload.box_codes.length && !payload.missing_codes.length) {
    errorMessage.value = '至少扫描一个箱号或登记一个缺件箱'
    return
  }
  submitting.value = true
  try {
    const result = await signBoxes(HANDOVER_ID, payload)
    infoMessage.value = result.message
    if (result.timeout) infoMessage.value = `[超时已自动重试] ${infoMessage.value}`
    boxInput.value = ''
    missingInput.value = ''
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '分箱签收失败'
  } finally {
    submitting.value = false
  }
}

// ── 换车 ────────────────────────────────────────────────────────
const showTransfer = ref(false)
const transferForm = ref<TransferPayload>({
  box_codes: [],
  new_trip_no: 'TRUCK-08',
  new_waybill_no: 'WB-2026-0008',
  new_carrier: '省博运输处·李安',
  team: '库房换车班',
  location: '中转月台',
  operator: '钱进',
  remark: '',
})

function openTransfer(boxCode: string) {
  errorMessage.value = ''
  infoMessage.value = ''
  transferForm.value = {
    box_codes: [boxCode],
    new_trip_no: 'TRUCK-08',
    new_waybill_no: 'WB-2026-0008',
    new_carrier: '省博运输处·李安',
    team: '库房换车班',
    location: '中转月台',
    operator: '钱进',
    remark: '',
  }
  showTransfer.value = true
}

async function submitTransfer() {
  errorMessage.value = ''
  infoMessage.value = ''
  submitting.value = true
  try {
    const result = await transferTrip(HANDOVER_ID, transferForm.value)
    infoMessage.value = result.message
    showTransfer.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '换车登记失败'
  } finally {
    submitting.value = false
  }
}

// ── 追溯 ────────────────────────────────────────────────────────
const trace = ref<BoxTrace | null>(null)

async function openTrace(boxCode: string) {
  errorMessage.value = ''
  try {
    trace.value = await traceBox(HANDOVER_ID, boxCode)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '追溯查询失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 14px;
}
.panel h3 { margin: 0 0 10px; font-size: 15px; }
.panel h4 { margin: 14px 0 6px; font-size: 13px; }
.meta-grid {
  display: grid;
  grid-template-columns: 110px 1fr 110px 1fr;
  gap: 6px 12px;
  margin: 0;
  font-size: 13px;
}
.meta-grid dt { color: var(--muted); }
.meta-grid dd { margin: 0; }
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  white-space: nowrap;
}
.badge-ok { background: #dcfae6; color: #067647; }
.badge-bad { background: #fee4e2; color: #b42318; }
.badge-warn { background: #fef0c7; color: #b54708; }
.badge-gray { background: #f2f4f7; color: #475467; }
.text-ok { color: #067647; }
.text-bad { color: #b42318; }
.text-muted { color: var(--muted); }
.info-text { color: #067647; font-size: 13px; }
.log-list, .chain-list, .follow-list {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.log-list { list-style: none; padding-left: 0; }
.log-list li { display: flex; flex-wrap: wrap; gap: 8px; }
.chain-list li { display: flex; flex-direction: column; gap: 2px; }
.modal-wide { width: min(760px, 100%); }
.analysis-form .grow { flex: 1 1 100%; }
.check-line { flex-direction: row !important; align-items: center; gap: 6px; }
.check-line input { width: auto; }
</style>
