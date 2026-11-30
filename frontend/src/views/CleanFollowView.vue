<template>
  <section class="page" data-module="clean_follow">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-legacy" type="button" @click="openLegacy">
          旧清洁单转回访
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出回访清单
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

    <!-- 待受理的居家清洁低分评价：补齐缺失的接办入口 -->
    <h3 class="section-title">待受理低分评价</h3>
    <table class="data-table" data-testid="pending-eval-table">
      <thead>
        <tr>
          <th>评价编号</th>
          <th>服务对象</th>
          <th>服务项</th>
          <th>评分</th>
          <th>反馈建议</th>
          <th>回访责任人</th>
          <th>接办入口</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in pendingLowEvals" :key="String(row.id)" :data-testid="`eval-row-${row.id}`">
          <td>{{ row['登记编号'] }}</td>
          <td>{{ row['评价对象'] }}</td>
          <td>{{ row['服务项'] }}</td>
          <td class="low-score">{{ row['评分'] }} 分</td>
          <td>{{ row['反馈建议'] }}</td>
          <td>{{ ownerOf(row) }}</td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              :data-testid="`accept-eval-${row.id}`"
              @click="acceptEval(row)"
            >
              受理为回访单
            </button>
          </td>
        </tr>
        <tr v-if="!pendingLowEvals.length">
          <td colspan="7" class="empty-state">暂无待受理的居家清洁低分评价</td>
        </tr>
      </tbody>
    </table>

    <!-- 回访单工作台 -->
    <h3 class="section-title">清洁回访单</h3>
    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>清洁项目</span>
        <input v-model="filters['清洁项目']" data-testid="filter-清洁项目" placeholder="按清洁项目检索" />
      </label>
      <label class="filter-item">
        <span>责任人</span>
        <input v-model="filters['责任人']" data-testid="filter-责任人" placeholder="按责任人检索" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table" data-testid="follow-table">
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
            <button class="link" type="button" :data-testid="`source-${row.id}`" @click="viewSource(row)">
              查看原评价
            </button>
            <button
              v-if="row.status !== '已办结'"
              class="link"
              type="button"
              :data-testid="`rework-${row.id}`"
              @click="doRework(row)"
            >
              发起补做
            </button>
            <button
              v-if="canCompleteRework(row)"
              class="link"
              type="button"
              :data-testid="`complete-${row.id}`"
              @click="doComplete(row)"
            >
              补做完工
            </button>
            <button
              v-if="row.status !== '已办结'"
              class="link"
              type="button"
              :data-testid="`close-${row.id}`"
              @click="doClose(row)"
            >
              结清投诉
            </button>
            <button
              v-if="row.status !== '已办结'"
              class="link"
              type="button"
              :data-testid="`handover-${row.id}`"
              @click="openHandover(row)"
            >
              转交下一班
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">暂无清洁回访单</td>
        </tr>
      </tbody>
    </table>

    <!-- 旧清洁单转回访 -->
    <div v-if="showLegacy" class="modal-backdrop" data-testid="legacy-modal">
      <form class="modal" @submit.prevent="submitLegacy">
        <h3>旧清洁单转回访</h3>
        <p class="page-desc">仅有旧低分建议时，凭原清洁单编号转入回访，原评价将原样留存。</p>
        <label class="create-field">
          <span>原清洁单编号</span>
          <input v-model="legacyForm.cleanCode" data-testid="legacy-code" placeholder="例如 HOUS-0002" required />
        </label>
        <label class="create-field">
          <span>操作人（须为该户回访责任人）</span>
          <input v-model="legacyForm.operator" data-testid="legacy-operator" placeholder="例如 李管家" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showLegacy = false">取消</button>
          <button class="btn primary" data-testid="submit-legacy" type="submit">确认转入</button>
        </div>
      </form>
    </div>

    <!-- 转交下一班 -->
    <div v-if="showHandover" class="modal-backdrop" data-testid="handover-modal">
      <form class="modal" @submit.prevent="submitHandover">
        <h3>转交下一班</h3>
        <p class="page-desc">结清失败时转交，诉求保持在办，已留存的处理凭据不会丢失。</p>
        <label class="create-field">
          <span>下一班责任人</span>
          <input v-model="handoverForm.nextOwner" data-testid="handover-owner" placeholder="例如 赵管家" required />
        </label>
        <label class="create-field">
          <span>转交备注</span>
          <input v-model="handoverForm.note" data-testid="handover-note" placeholder="本轮未结项目说明" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showHandover = false">取消</button>
          <button class="btn primary" data-testid="submit-handover" type="submit">确认转交</button>
        </div>
      </form>
    </div>

    <!-- 原评价来源 -->
    <div v-if="sourceDetail" class="modal-backdrop" data-testid="source-modal" @click.self="sourceDetail = null">
      <div class="modal">
        <h3>回访来源（原样留存）</h3>
        <dl class="dag-detail">
          <dt>来源类型</dt><dd>{{ sourceDetail.source_type }}</dd>
          <dt>原清洁单编号</dt><dd>{{ sourceDetail.snapshot['原清洁单编号'] }}</dd>
          <dt>原评价评分</dt><dd>{{ sourceDetail.snapshot['原评价评分'] }} 分</dd>
          <dt>原评价建议</dt><dd>{{ sourceDetail.snapshot['原评价建议'] }}</dd>
        </dl>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="sourceDetail = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条清洁回访单</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptCleanFollow,
  closeCleanFollow,
  completeRework,
  downloadEntries,
  handoverCleanFollow,
  listEntries,
  moduleMeta,
  scheduleRework,
  transferLegacyClean,
  viewFollowSource,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('clean_follow')
const rows = ref<EntryRow[]>([])
const evalRows = ref<EntryRow[]>([])
const elders = ref<EntryRow[]>([])
const reworkRows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})

const showLegacy = ref(false)
const legacyForm = ref({ cleanCode: '', operator: '' })
const showHandover = ref(false)
const handoverForm = ref({ followId: 0, nextOwner: '', note: '' })
const sourceDetail = ref<Record<string, any> | null>(null)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status !== '已办结').length },
  { label: meta.metrics[2], value: rows.value.filter((row) => row.status === '已办结').length },
])

const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// 居家清洁、评分低于 3 分、且尚未被回访归集的评价
const pendingLowEvals = computed(() =>
  evalRows.value.filter((row) => {
    const item = String(row['服务项'] ?? '')
    const isClean = item.startsWith('house_clean') || item.startsWith('居家清洁')
    const score = Number(row['评分'] ?? 0)
    return isClean && score < 3 && !row['回访单ID']
  }),
)

function ownerOf(row: EntryRow): string {
  const elder = elders.value.find((item) => Number(item.id) === Number(row['关联老人ID']))
  return String(elder?.['负责人'] ?? '—')
}

function canCompleteRework(row: EntryRow): boolean {
  const reworkId = Number(row['补做单ID'])
  if (!reworkId) return false
  // 仅当补做上门单尚未完工（非已确认）时提供完工登记入口
  const rework = reworkRows.value.find((item) => Number(item.id) === reworkId)
  return !!rework && rework.status !== '已确认'
}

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

function openLegacy() {
  legacyForm.value = { cleanCode: '', operator: '' }
  errorMessage.value = ''
  showLegacy.value = true
}

async function submitLegacy() {
  errorMessage.value = ''
  try {
    const result = await transferLegacyClean(legacyForm.value.cleanCode, legacyForm.value.operator)
    if (!result.ok) throw new Error(result.message)
    showLegacy.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '转入失败'
  }
}

async function acceptEval(row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await acceptCleanFollow(Number(row.id), ownerOf(row))
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理失败'
  }
}

async function doRework(row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await scheduleRework(Number(row.id), String(row['责任人']))
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '发起补做失败'
  }
}

async function doComplete(row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await completeRework(Number(row['补做单ID']))
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '完工登记失败'
  }
}

async function doClose(row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await closeCleanFollow(Number(row.id), String(row['责任人']))
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '结清失败'
  }
}

function openHandover(row: EntryRow) {
  handoverForm.value = { followId: Number(row.id), nextOwner: '', note: '' }
  errorMessage.value = ''
  showHandover.value = true
}

async function submitHandover() {
  errorMessage.value = ''
  try {
    const result = await handoverCleanFollow(
      handoverForm.value.followId,
      handoverForm.value.nextOwner,
      handoverForm.value.note,
    )
    if (!result.ok) throw new Error(result.message)
    showHandover.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '转交失败'
  }
}

async function viewSource(row: EntryRow) {
  errorMessage.value = ''
  try {
    sourceDetail.value = await viewFollowSource(Number(row.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '来源读取失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const [followPage, evalPage, elderPage, cleanPage] = await Promise.all([
      listEntries(meta.key, filters.value),
      listEntries('service_eval', {}),
      listEntries('elder', {}),
      listEntries('house_clean', {}),
    ])
    rows.value = followPage.items
    total.value = followPage.total
    evalRows.value = evalPage.items
    elders.value = elderPage.items
    reworkRows.value = cleanPage.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回访数据读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.section-title {
  margin: 18px 0 8px;
  font-size: 15px;
}
.low-score {
  color: #b42318;
  font-weight: 600;
}
.status-legend {
  display: flex;
  gap: 14px;
  color: var(--muted);
  font-size: 12px;
  margin: 0 0 12px;
}
</style>
