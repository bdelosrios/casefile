<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { mdiArrowLeft, mdiDownload, mdiPlus, mdiEyeOutline, mdiDraw, mdiCloseCircleOutline, mdiCheck, mdiSend, mdiRefresh } from '@mdi/js'
import { api } from '../api'
import { say, fail } from '../session'
import { t, when, list } from '../i18n'
import ConcernInput from '../components/ConcernInput.vue'

const props = defineProps({ uid: { type: String, required: true } })
const router = useRouter()
const tab = ref('documents')
const item = ref(null)
const checklist = ref(null)
const registers = ref(null)
const members = ref([])
const busy = ref(false)
const viewer = reactive({ open: false, url: '', title: '' })
const adding = ref(false)
const types = list('documents.types')
const blank = () => ({ title: '', type: types[0].value, origin: 'creado', required_signature: 'ninguna', file: null, same: true, concern: { nadie_en_particular: false, personas: [] } })
const form = reactive(blank())
const withdrawing = reactive({ open: false, document: null, reason: '' })
const asking = reactive({ open: false, asked: null, what: '', purpose: '' })
const base = computed(() => `/api/case-files/${props.uid}`)
const stateColor = { borrador: 'grey', en_firma: 'primary', firmado: 'success', incorporado: 'secondary', retirado: 'error' }
const checkColor = { cumplido: 'success', en_curso: 'primary', falta: 'error', por_confirmar: 'warning', no_aplica: 'grey' }

async function refresh() {
  try {
    item.value = await api.get(base.value)
    checklist.value = await api.get(`${base.value}/checklist`)
    if (tab.value === 'registers') await loadRegisters()
  } catch (error) { fail(error) }
}
async function loadRegisters() {
  try { registers.value = await api.get(`${base.value}/registers`) } catch (error) { fail(error) }
}
async function run(action, message) {
  busy.value = true
  try {
    await action()
    if (message) say(message)
    await refresh()
  } catch (error) { fail(error) } finally { busy.value = false }
}
function view(document) {
  Object.assign(viewer, { open: true, title: document.title, url: `${base.value}/documents/${document.uid}/content` })
}
function add() {
  return run(async () => {
    const data = new FormData()
    data.append('title', form.title)
    data.append('type', form.type)
    data.append('origin', form.origin)
    data.append('required_signature', form.required_signature)
    data.append('file', Array.isArray(form.file) ? form.file[0] : form.file)
    if (!form.same) data.append('concern', JSON.stringify(form.concern))
    await api.upload(`${base.value}/documents`, data)
    adding.value = false
    Object.assign(form, blank())
  }, t('documents.added'))
}
function withdraw() {
  return run(async () => {
    await api.post(`${base.value}/documents/${withdrawing.document.uid}/withdraw`, { reason: withdrawing.reason })
    Object.assign(withdrawing, { open: false, document: null, reason: '' })
  }, t('documents.withdrawn'))
}
function decide(document, decision) {
  return run(() => api.post(`${base.value}/documents/${document.uid}/proposal/${decision}`), t(`documents.proposal_${decision}`))
}
function answer(requirement, applies) {
  return run(() => api.post(`${base.value}/checklist`, { requisito: requirement.id, aplica: applies }))
}
async function openAsk() {
  try {
    members.value = (await api.get('/api/members')).members
    Object.assign(asking, { open: true, asked: members.value[0] && members.value[0].code, what: '', purpose: '' })
  } catch (error) { fail(error) }
}
function ask() {
  return run(async () => {
    await api.post(`${base.value}/requests`, { asked: asking.asked, what: asking.what, purpose: asking.purpose })
    asking.open = false
  }, t('requests.sent'))
}
function who(actor) {
  return actor ? `${actor.nombre || actor.identificador}${actor.organismo ? ` (${actor.organismo})` : ''}` : ''
}
onMounted(refresh)
</script>

<template>
  <div v-if="item">
    <div class="d-flex align-center mb-2">
      <v-btn :icon="mdiArrowLeft" variant="text" :aria-label="t('common.back')" to="/expedientes" />
      <div class="ml-2">
        <h1 class="text-h6" data-test="case-file-subject">{{ item.subject }}</h1>
        <div class="text-body-2 text-medium-emphasis">
          {{ t('case_file.number') }} {{ item.iuie }} · {{ item.procedure.name }} · {{ item.unit.name }}
        </div>
      </div>
      <v-spacer />
      <v-btn :icon="mdiRefresh" variant="text" :aria-label="t('common.refresh')" @click="refresh" />
      <v-btn :prepend-icon="mdiDownload" :href="`${base}/package`" data-test="export">{{ t('case_file.export') }}</v-btn>
    </div>
    <div class="d-flex align-center flex-wrap mb-4" style="gap: 8px">
      <v-chip size="small" :color="item.in_node ? 'success' : 'warning'">{{ item.in_node ? t('case_file.in_node') : t('case_file.not_in_node') }}</v-chip>
      <v-chip size="small">{{ t('case_file.concerns') }}: {{ item.concern.nadie_en_particular ? t('concern.nobody_short') : item.concern.personas.map((p) => `${p.nombre} (${t('concern.short_' + p.relacion)})`).join(', ') }}</v-chip>
      <span class="text-caption text-medium-emphasis">{{ t('case_file.identifier') }} <code>{{ item.uid }}</code></span>
    </div>

    <v-tabs v-model="tab" color="primary" class="mb-4">
      <v-tab value="documents" data-test="tab-documents">{{ t('case_file.tab_documents') }} ({{ item.documents.length }})</v-tab>
      <v-tab value="checklist" data-test="tab-checklist">{{ t('case_file.tab_checklist') }}</v-tab>
      <v-tab value="requests" data-test="tab-requests">{{ t('case_file.tab_requests') }} ({{ item.requests.length }})</v-tab>
      <v-tab value="registers" data-test="tab-registers" @click="loadRegisters">{{ t('case_file.tab_registers') }}</v-tab>
    </v-tabs>

    <div>
      <section v-if="tab === 'documents'">
        <div class="d-flex mb-2"><v-spacer /><v-btn color="primary" variant="flat" :prepend-icon="mdiPlus" data-test="add-document" @click="adding = true">{{ t('documents.add') }}</v-btn></div>
        <v-card>
          <v-table>
            <thead><tr><th>{{ t('documents.number') }}</th><th>{{ t('documents.title') }}</th><th>{{ t('documents.state') }}</th><th>{{ t('documents.signature') }}</th><th>{{ t('documents.origin') }}</th><th /></tr></thead>
            <tbody>
              <tr v-for="document in item.documents" :key="document.uid" :data-test="`document-${document.index_number}`">
                <td>{{ document.index_number }}</td>
                <td>
                  {{ document.title }}
                  <div class="text-caption text-medium-emphasis">{{ document.type }} · {{ when(document.issued_at) }} · {{ document.issuer.nombre || document.issuer.name }}</div>
                  <v-chip v-if="document.proposed" size="x-small" color="warning" class="mt-1">{{ t('documents.proposed') }}</v-chip>
                </td>
                <td><v-chip size="small" :color="stateColor[document.state]">{{ t(`state.${document.state}`) }}</v-chip></td>
                <td>
                  <span v-if="document.required_signature === 'ninguna'" class="text-medium-emphasis">{{ t('documents.no_signature') }}</span>
                  <span v-else>{{ t('sign.kind_' + document.required_signature) }}<span v-if="document.signatures.length"> · {{ document.signatures.length }}</span></span>
                </td>
                <td>{{ t(`origin.${document.origin}`) }}</td>
                <td class="text-right" style="white-space: nowrap">
                  <v-btn size="small" variant="text" :icon="mdiEyeOutline" :title="t('documents.view')" :aria-label="t('documents.view')" data-test="view" @click="view(document)" />
                  <template v-if="document.proposed">
                    <v-btn size="small" color="success" class="mr-1" :prepend-icon="mdiCheck" @click="decide(document, 'accept')">{{ t('documents.accept') }}</v-btn>
                    <v-btn size="small" color="error" @click="decide(document, 'discard')">{{ t('documents.discard') }}</v-btn>
                  </template>
                  <template v-else>
                    <v-btn v-if="document.state === 'borrador'" size="small" color="primary" :prepend-icon="mdiDraw" data-test="to-signature" @click="router.push({ name: 'sign', params: { uid, document: document.uid } })">{{ t('documents.put_to_signature') }}</v-btn>
                    <v-btn v-if="document.state === 'en_firma'" size="small" :color="document.slots.some((s) => s.yours) ? 'secondary' : undefined" :prepend-icon="mdiDraw" data-test="go-sign" @click="router.push({ name: 'sign', params: { uid, document: document.uid } })">{{ document.slots.some((s) => s.yours) ? t('documents.sign') : t('documents.see_signature') }}</v-btn>
                    <v-btn v-if="document.state === 'firmado'" size="small" variant="text" @click="router.push({ name: 'sign', params: { uid, document: document.uid } })">{{ t('documents.signatures') }}</v-btn>
                    <v-btn v-if="['borrador', 'en_firma'].includes(document.state)" size="small" variant="text" :icon="mdiCloseCircleOutline" :title="t('documents.withdraw')" :aria-label="t('documents.withdraw')" @click="Object.assign(withdrawing, { open: true, document, reason: '' })" />
                  </template>
                </td>
              </tr>
              <tr v-if="!item.documents.length"><td colspan="6" class="text-medium-emphasis">{{ t('documents.empty') }}</td></tr>
            </tbody>
          </v-table>
        </v-card>
        <p class="text-caption mt-2">{{ t('documents.index_note') }} <code>{{ item.index_hash.slice(0, 24) }}…</code></p>
      </section>

      <section v-if="tab === 'checklist'">
        <v-alert v-if="!checklist || !checklist.procedimiento" type="info" variant="tonal" :text="t('checklist.none')" />
        <template v-else>
          <p class="text-body-2 mb-3">{{ t('checklist.intro', { name: checklist.procedimiento.nombre, version: checklist.procedimiento.version }) }}</p>
          <v-card v-for="requirement in checklist.requisitos" :key="requirement.id" class="mb-3 pa-4" :data-test="`requirement-${requirement.id}`">
            <div class="d-flex align-center flex-wrap" style="gap: 6px">
              <v-chip size="small" :color="checkColor[requirement.estado]" class="mr-3" :data-test="`requirement-state-${requirement.id}`">{{ t(`checklist.${requirement.estado}`) }}</v-chip>
              <strong>{{ requirement.nombre }}</strong>
            </div>
            <div v-if="requirement.condicion" class="d-flex align-center flex-wrap mt-2" style="gap: 6px">
              <template v-if="requirement.condicion">
                <span class="text-body-2 mr-2">{{ t('checklist.only_if') }} {{ requirement.condicion }}</span>
                <v-btn size="small" class="mr-1" :data-test="`applies-${requirement.id}`" @click="answer(requirement, true)">{{ t('checklist.applies') }}</v-btn>
                <v-btn size="small" :data-test="`not-applies-${requirement.id}`" @click="answer(requirement, false)">{{ t('checklist.does_not_apply') }}</v-btn>
              </template>
            </div>
            <blockquote class="quote text-body-2 mt-3">
              «{{ requirement.cita.texto }}»
              <div class="text-caption text-medium-emphasis">{{ requirement.cita.fuente }}<span v-if="requirement.cita.articulo">, {{ t('checklist.article') }} {{ requirement.cita.articulo }}</span> · {{ requirement.cita_vigente === false ? t('checklist.unverified') : t('checklist.verified') }}</div>
            </blockquote>
            <div class="text-body-2 mt-2">
              <span v-if="requirement.paso">{{ t('checklist.step') }} {{ requirement.paso.nombre }} · </span>{{ t('checklist.expected') }} <code>{{ requirement.documento_esperado.tipo }}</code> · {{ t('checklist.provided_by_' + requirement.documento_esperado.quien_lo_aporta) }}
              <span v-for="document in requirement.documentos" :key="document.uid"> · {{ document.titulo }} ({{ t(`state.${document.estado}`) }})</span>
            </div>
          </v-card>
          <v-card v-if="checklist.no_se_puede_exigir.length" class="mb-3 pa-4">
            <strong>{{ t('checklist.cannot_demand') }}</strong>
            <ul class="ml-5 mt-2 text-body-2"><li v-for="entry in checklist.no_se_puede_exigir" :key="entry.nombre">{{ entry.nombre }} <span class="text-medium-emphasis">({{ entry.cita.fuente }}<span v-if="entry.cita.articulo">, {{ t('checklist.article') }} {{ entry.cita.articulo }}</span>)</span></li></ul>
          </v-card>
          <v-card v-if="checklist.vacios.length" class="pa-4">
            <strong>{{ t('checklist.gaps') }}</strong>
            <ul class="ml-5 mt-2 text-body-2"><li v-for="gap in checklist.vacios" :key="gap.asunto"><strong>{{ gap.asunto }}:</strong> {{ gap.explicacion }}</li></ul>
          </v-card>
        </template>
      </section>

      <section v-if="tab === 'requests'">
        <div class="d-flex mb-2"><p class="text-body-2">{{ t('requests.intro') }}</p><v-spacer /><v-btn color="primary" variant="flat" :prepend-icon="mdiSend" data-test="ask" @click="openAsk">{{ t('requests.new') }}</v-btn></div>
        <v-card>
          <v-table>
            <thead><tr><th>{{ t('requests.asked') }}</th><th>{{ t('requests.what') }}</th><th>{{ t('requests.purpose') }}</th><th>{{ t('requests.status') }}</th><th>{{ t('requests.date') }}</th></tr></thead>
            <tbody>
              <tr v-for="request in item.requests" :key="request.id">
                <td>{{ request.asked.name || request.asked.code }}</td><td>{{ request.what }}</td><td>{{ request.purpose }}</td>
                <td><v-chip size="small" :color="request.status === 'answered' ? 'success' : 'primary'">{{ t(`requests.status_${request.status}`) }}</v-chip></td>
                <td class="num">{{ when(request.created_at) }}</td>
              </tr>
              <tr v-if="!item.requests.length"><td colspan="5" class="text-medium-emphasis">{{ t('requests.empty') }}</td></tr>
            </tbody>
          </v-table>
        </v-card>
      </section>

      <section v-if="tab === 'registers'">
        <template v-if="registers">
          <div class="mb-3">
            <v-chip size="small" class="mr-2" :color="registers.chains.trace ? 'success' : 'error'">{{ t('registers.trace') }}: {{ registers.chains.trace ? t('registers.chain_ok') : t('registers.chain_broken') }}</v-chip>
            <v-chip size="small" class="mr-2" :color="registers.chains.access ? 'success' : 'error'">{{ t('registers.access') }}: {{ registers.chains.access ? t('registers.chain_ok') : t('registers.chain_broken') }}</v-chip>
            <v-chip v-if="registers.node" size="small" :color="registers.node.registers_match_node ? 'success' : 'error'">{{ registers.node.registers_match_node ? t('registers.anchored') : t('registers.not_anchored') }}</v-chip>
            <v-chip v-else size="small" color="warning">{{ t('registers.node_unreachable') }}</v-chip>
          </div>
          <h2 class="text-subtitle-1 mb-1">{{ t('registers.access') }}</h2>
          <p class="text-caption mb-2">{{ t('registers.access_note') }}</p>
          <v-card class="mb-4"><v-table density="compact">
            <thead><tr><th>#</th><th>{{ t('registers.when') }}</th><th>{{ t('registers.who') }}</th><th>{{ t('registers.purpose') }}</th><th>{{ t('registers.via') }}</th><th>{{ t('registers.result') }}</th></tr></thead>
            <tbody><tr v-for="entry in registers.access" :key="entry.n" :data-test="`access-${entry.n}`">
              <td>{{ entry.n }}</td><td class="num">{{ when(entry.en) }}</td><td>{{ who(entry.actor) }} <span class="text-caption">· {{ t('actor.' + entry.actor.tipo) }}</span></td>
              <td>{{ entry.finalidad }}</td><td>{{ t('via.' + entry.via) }}</td>
              <td><v-chip size="x-small" :color="entry.resultado === 'permitido' ? 'success' : 'error'">{{ t('registers.' + entry.resultado) }}</v-chip></td>
            </tr></tbody>
          </v-table></v-card>
          <h2 class="text-subtitle-1 mb-1">{{ t('registers.trace') }}</h2>
          <v-card class="mb-4"><v-table density="compact">
            <thead><tr><th>#</th><th>{{ t('registers.when') }}</th><th>{{ t('registers.action') }}</th><th>{{ t('registers.who') }}</th><th>{{ t('registers.hash') }}</th></tr></thead>
            <tbody><tr v-for="entry in registers.trace" :key="entry.n">
              <td>{{ entry.n }}</td><td class="num">{{ when(entry.en) }}</td><td>{{ t('action.' + entry.accion) }}</td><td>{{ who(entry.actor) }}</td><td><code>{{ entry.hash.slice(0, 12) }}</code></td>
            </tr></tbody>
          </v-table></v-card>
          <h2 class="text-subtitle-1 mb-1">{{ t('registers.acts') }}</h2>
          <v-card><v-table density="compact">
            <thead><tr><th>#</th><th>{{ t('registers.when') }}</th><th>{{ t('registers.type') }}</th><th>{{ t('registers.document') }}</th></tr></thead>
            <tbody>
              <tr v-for="entry in registers.acts" :key="entry.n"><td>{{ entry.n }}</td><td class="num">{{ when(entry.emitido_en) }}</td><td>{{ entry.tipo }}</td><td><code>{{ entry.documento }}</code></td></tr>
              <tr v-if="!registers.acts.length"><td colspan="4" class="text-medium-emphasis">{{ t('registers.no_acts') }}</td></tr>
            </tbody>
          </v-table></v-card>
        </template>
      </section>
    </div>

    <v-dialog v-model="viewer.open" max-width="1000">
      <v-card :title="viewer.title">
        <v-card-text><p class="text-caption mb-2">{{ t('documents.view_note') }}</p><iframe v-if="viewer.open" :src="viewer.url" :title="viewer.title" style="width: 100%; height: 70vh; border: 0" /></v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" @click="viewer.open = false; refresh()">{{ t('common.close') }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog v-model="adding" max-width="760">
      <v-card :title="t('documents.add')">
        <v-card-text>
          <v-text-field v-model="form.title" :label="t('documents.title')" name="title" />
          <v-row dense>
            <v-col cols="12" sm="4"><v-select v-model="form.type" :items="types" :label="t('documents.type')" data-test="document-type" /></v-col>
            <v-col cols="12" sm="4"><v-select v-model="form.origin" :items="[{ value: 'creado', title: t('origin.creado') }, { value: 'presentado', title: t('origin.presentado') }]" :label="t('documents.origin')" /></v-col>
            <v-col cols="12" sm="4"><v-select v-model="form.required_signature" :items="[{ value: 'ninguna', title: t('documents.no_signature') }, { value: 'simple', title: t('sign.kind_simple') }, { value: 'avanzada', title: t('sign.kind_avanzada') }]" :label="t('documents.required_signature')" data-test="required-signature" /></v-col>
          </v-row>
          <v-file-input v-model="form.file" accept="application/pdf" :label="t('documents.file')" variant="outlined" density="comfortable" name="file" />
          <v-checkbox v-model="form.same" :label="t('documents.same_concern')" density="compact" hide-details />
          <ConcernInput v-if="!form.same" v-model="form.concern" />
        </v-card-text>
        <v-card-actions>
          <v-spacer /><v-btn variant="text" @click="adding = false">{{ t('common.cancel') }}</v-btn>
          <v-btn color="primary" variant="flat" :loading="busy" :disabled="!form.title || !form.file" data-test="save-document" @click="add">{{ t('common.add') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog v-model="withdrawing.open" max-width="520">
      <v-card :title="t('documents.withdraw')">
        <v-card-text><p class="text-body-2 mb-3">{{ t('documents.withdraw_note') }}</p><v-textarea v-model="withdrawing.reason" :label="t('documents.reason')" rows="2" /></v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" @click="withdrawing.open = false">{{ t('common.cancel') }}</v-btn><v-btn color="error" variant="flat" :loading="busy" @click="withdraw">{{ t('documents.withdraw') }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog v-model="asking.open" max-width="620">
      <v-card :title="t('requests.new')">
        <v-card-text>
          <v-select v-model="asking.asked" :items="members" item-title="name" item-value="code" :label="t('requests.asked')" />
          <v-text-field v-model="asking.what" :label="t('requests.what')" name="what" />
          <v-text-field v-model="asking.purpose" :label="t('requests.purpose')" :hint="t('requests.purpose_hint')" persistent-hint name="purpose" />
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn variant="text" @click="asking.open = false">{{ t('common.cancel') }}</v-btn><v-btn color="primary" variant="flat" :loading="busy" :disabled="!asking.asked || !asking.what || !asking.purpose" data-test="send-request" @click="ask">{{ t('requests.send') }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
