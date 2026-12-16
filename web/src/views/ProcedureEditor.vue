<script setup>
// The administrator writes or edits a procedure: every field of the procedure
// file, one box per item. Saving sends the whole file; the server answers with
// the place of each problem and saves nothing until there is none.
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { mdiArrowDown, mdiArrowLeft, mdiArrowUp, mdiDeleteOutline, mdiPlus } from '@mdi/js'
import { api } from '../api'
import { say, fail } from '../session'
import { t, list } from '../i18n'
import CiteFields from '../components/CiteFields.vue'

const props = defineProps({ code: { type: String, default: '' } })
const router = useRouter()

const FORMAT = 'procedimiento-0.1-draft'
const cite = (from = {}) => ({ fuente: from.fuente || null, articulo: from.articulo || '', texto: from.texto || '' })
const blank = {
  pasos: (from = {}) => ({ id: from.id || '', nombre: from.nombre || '', quien: from.quien || '', plazo: from.plazo || '', cita: cite(from.cita) }),
  requisitos: (from = {}) => ({
    id: from.id || '', nombre: from.nombre || '', descripcion: from.descripcion || '', condicion: from.condicion || '', paso: from.paso || null,
    documento: { tipo: from.documento?.tipo || null, quien_lo_aporta: from.documento?.quien_lo_aporta || 'interesado', firma: from.documento?.firma || 'ninguna' },
    cita: cite(from.cita),
  }),
  no_se_puede_exigir: (from = {}) => ({ nombre: from.nombre || '', cita: cite(from.cita) }),
  vacios: (from = {}) => ({ asunto: from.asunto || '', explicacion: from.explicacion || '' }),
}
const form = reactive({ codigo: '', nombre: '', resumen: '', pasos: [], requisitos: [], no_se_puede_exigir: [], vacios: [] })
const loaded = ref(null)          // the stored version the form started from
const sources = ref([])
const units = ref([])
const found = ref([])             // problems the server reported, each with its place
const busy = ref(false)
const ready = ref(false)
const reading = reactive({ open: false, data: null })
const adding = reactive({ open: false, replacing: '', id: '', titulo: '', cita: '', url: '', texto: '' })
const removing = reactive({ open: false, item: null })

const types = list('documents.types')
const providers = ['interesado', 'organismo', 'otro_organismo'].map((value) => ({ value, title: t('editor.provided_by_' + value) }))
const signatures = ['ninguna', 'simple', 'avanzada'].map((value) => ({ value, title: t('editor.signature_' + value) }))
const actors = computed(() => [t('editor.provided_by_interesado'), ...units.value])

// Optional fields left empty are not stored at all.
function tidy(item) {
  const out = {}
  for (const [key, value] of Object.entries(item)) {
    if (value && typeof value === 'object') out[key] = tidy(value)
    else if (typeof value === 'string' ? value.trim() : value != null) out[key] = typeof value === 'string' ? value.trim() : value
  }
  return out
}
const required = { requisitos: true, no_se_puede_exigir: true }
function file() {
  const out = { formato: FORMAT, codigo: form.codigo.trim(), nombre: form.nombre.trim() }
  if (form.resumen.trim()) out.resumen = form.resumen.trim()
  for (const section of ['pasos', 'requisitos', 'no_se_puede_exigir', 'vacios']) {
    const items = form[section].map((item) => {
      const kept = tidy(item)
      if (kept.cita) delete kept.cita.huerfana
      if (kept.cita && !Object.keys(kept.cita).length && !required[section]) delete kept.cita
      if (section === 'requisitos') kept.documento = kept.documento || {}
      return kept
    })
    if (items.length || section === 'requisitos') out[section] = items
  }
  return out
}
const asData = computed(() => JSON.stringify(file(), null, 2))

// Every quote of the form, with its place as the server names it.
function cites() {
  const out = []
  for (const section of ['pasos', 'requisitos', 'no_se_puede_exigir']) {
    form[section].forEach((item, index) => out.push({ section, place: `${section}/${index}/cita`, cite: item.cita }))
  }
  return out
}
// A quote that lost its source (deleted, or replaced by a text that no longer
// has the passage) keeps its words and loses the reference: a person picks again.
function unlink(entry) {
  entry.cite.fuente = null
  entry.cite.huerfana = true
}
// Quotes without a source: the procedure cannot be saved while there is one.
const incomplete = computed(() => cites().filter(({ section, cite: c }) =>
  !c.fuente && (required[section] || c.texto.trim() || c.articulo.trim())).map((entry) => entry.place + '/fuente'))
function problems(place) {
  const out = found.value.filter((p) => p.donde === place).map((p) => t('editor.problem_' + p.motivo))
  const orphan = cites().find((entry) => entry.place + '/fuente' === place && entry.cite.huerfana && !entry.cite.fuente)
  if (orphan && !out.length) out.push(t('editor.problem_fuente_eliminada'))
  return out
}
const name = (place) => place.replaceAll('/', '-')

function add(section) {
  const prefix = { pasos: 'P', requisitos: 'R' }[section]
  const item = blank[section]()
  if (prefix) {
    let n = form[section].length + 1
    while (form[section].some((other) => other.id === prefix + n)) n += 1
    item.id = prefix + n
  }
  form[section].push(item)
}
function move(section, index, by) {
  const items = form[section]
  const [item] = items.splice(index, 1)
  items.splice(index + by, 0, item)
  found.value = []
}
function remove(section, index) {
  const [gone] = form[section].splice(index, 1)
  // a requirement linked to a step that is removed stays, without the link
  if (section === 'pasos') form.requisitos.filter((item) => item.paso === gone.id).forEach((item) => { item.paso = null })
  found.value = []
}
// The link is by identifier: renaming a step keeps its requirements linked.
function renameStep(step, id) {
  form.requisitos.filter((item) => step.id && item.paso === step.id).forEach((item) => { item.paso = id })
  step.id = id
}
const stepChoices = computed(() => form.pasos.filter((step) => step.id).map((step) => ({ value: step.id, title: `${step.id} · ${step.nombre}` })))
const askedIn = (step) => form.requisitos.filter((item) => step.id && item.paso === step.id)

async function load() {
  try {
    sources.value = (await api.get('/api/legal-sources')).fuentes
    units.value = (await api.get('/api/admin/users')).units.map((unit) => unit.name)
    if (props.code) {
      const all = (await api.get('/api/procedures')).procedimientos
      const mine = all.find((procedure) => procedure.codigo === props.code)
      if (!mine) { router.replace('/administracion/procedimientos'); return }
      const last = Math.max(...mine.versiones.map((version) => version.version))
      const stored = await api.get(`/api/procedures/${encodeURIComponent(props.code)}/versions/${last}`)
      loaded.value = stored
      const data = stored.procedimiento
      Object.assign(form, { codigo: data.codigo, nombre: data.nombre, resumen: data.resumen || '' })
      for (const section of Object.keys(blank)) form[section] = (data[section] || []).map(blank[section])
      // quotes the stored version can no longer stand on: their source was deleted or replaced
      const stale = stored.citas_por_revisar || []
      cites().filter((entry) => stale.some((place) => place.startsWith(entry.place + '/'))).forEach(unlink)
    }
    ready.value = true
  } catch (error) { fail(error) }
}

async function save(publish) {
  busy.value = true
  found.value = []
  try {
    const saved = await api.post('/api/admin/procedures', { procedimiento: file(), publicar: publish })
    say(t(publish ? 'editor.saved_published' : 'editor.saved_draft', { n: saved.version }))
    router.push('/administracion/procedimientos')
  } catch (error) {
    if (error.problems.length) {
      found.value = error.problems
      say(t('editor.problems', { n: error.problems.length }), 'error')
    } else fail(error)
  } finally { busy.value = false }
}

async function read(key) {
  try { Object.assign(reading, { open: true, data: await api.get(`/api/legal-sources/${key}`) }) } catch (error) { fail(error) }
}
const emptySource = () => ({ open: false, replacing: '', id: '', titulo: '', cita: '', url: '', texto: '' })
const usedHere = (key) => cites().filter((entry) => entry.cite.fuente === key)
async function refreshSources() {
  sources.value = (await api.get('/api/legal-sources')).fuentes
}
async function openReplace(item) {
  try {
    const data = await api.get(`/api/legal-sources/${item.id}`)
    Object.assign(adding, { open: true, replacing: item.id, id: item.id, titulo: data.titulo, cita: data.cita, url: data.url, texto: data.texto })
  } catch (error) { fail(error) }
}
async function saveSource() {
  const content = { titulo: adding.titulo, cita: adding.cita, url: adding.url, texto: adding.texto }
  try {
    if (adding.replacing) {
      const using = usedHere(adding.replacing)
      const answer = await api.post(`/api/admin/legal-sources/${adding.replacing}`, { accion: 'reemplazar', ...content, citas: using.map((entry) => entry.cite.texto) })
      const lost = using.filter((entry, index) => !answer.citas_encontradas[index])
      lost.forEach(unlink)
      found.value = []
      say(lost.length ? t('editor.source_replaced_lost', { n: lost.length }) : t('editor.source_replaced'), lost.length ? 'warning' : 'success')
    } else {
      await api.post('/api/legal-sources', { id: adding.id, ...content })
      say(t('editor.source_added'))
    }
    await refreshSources()
    Object.assign(adding, emptySource())
  } catch (error) { fail(error) }
}
async function removeSource() {
  const key = removing.item.id
  try {
    await api.post(`/api/admin/legal-sources/${key}`, { accion: 'eliminar' })
    const using = usedHere(key)
    using.forEach(unlink)
    found.value = []
    await refreshSources()
    removing.open = false
    say(using.length ? t('editor.source_removed_lost', { n: using.length }) : t('editor.source_removed'), using.length ? 'warning' : 'success')
  } catch (error) { fail(error) }
}
onMounted(load)
</script>

<template>
  <div class="d-flex align-center mb-2">
    <v-btn variant="text" :prepend-icon="mdiArrowLeft" to="/administracion/procedimientos">{{ t('common.back') }}</v-btn>
    <h1 class="text-h5 ml-2">{{ code ? t('editor.title_edit') : t('editor.title_new') }}</h1>
  </div>
  <p class="text-body-2 mb-3">{{ t('editor.intro') }}</p>

  <template v-if="ready">
    <v-alert type="info" variant="tonal" density="compact" class="mb-4 text-body-2" data-test="record">
      <strong>{{ t('editor.record') }}</strong>
      <ul class="ml-5">
        <li v-if="loaded">{{ t('editor.record_loaded', { n: loaded.version, next: loaded.version + 1, estado: t('editor.state_' + loaded.estado), autor: loaded.propuesto_por?.nombre }) }}</li>
        <li v-else>{{ t('editor.record_new') }}</li>
        <li>{{ t('editor.record_pinned') }}</li>
        <li>{{ t('editor.record_rejected') }}</li>
      </ul>
    </v-alert>

    <v-card class="pa-4 mb-4">
      <h2 class="text-subtitle-1 mb-2">{{ t('editor.general') }}</h2>
      <v-row dense>
        <v-col cols="12" md="4"><v-text-field v-model="form.codigo" name="codigo" :label="t('editor.code')" :hint="t('editor.code_hint')" persistent-hint :readonly="!!code" :error-messages="problems('codigo')" /></v-col>
        <v-col cols="12" md="8"><v-text-field v-model="form.nombre" name="nombre" :label="t('editor.name')" :error-messages="problems('nombre')" /></v-col>
        <v-col cols="12"><v-textarea v-model="form.resumen" name="resumen" :label="t('editor.summary')" :hint="t('editor.summary_hint')" persistent-hint rows="2" auto-grow /></v-col>
      </v-row>
    </v-card>

    <v-card class="pa-4 mb-4" data-test="editor-sources">
      <div class="d-flex align-center">
        <h2 class="text-subtitle-1">{{ t('editor.sources') }} ({{ sources.length }})</h2><v-spacer />
        <v-btn size="small" variant="tonal" :prepend-icon="mdiPlus" data-test="add-source" @click="Object.assign(adding, emptySource(), { open: true })">{{ t('editor.add_source') }}</v-btn>
      </div>
      <p class="text-body-2 mb-1">{{ t('editor.sources_note') }}</p>
      <v-list density="compact" lines="two">
        <v-list-item v-for="item in sources" :key="item.id" :title="item.titulo" :data-test="`editor-source-${item.id}`">
          <v-list-item-subtitle>{{ item.cita }} · {{ item.id }} · {{ t('editor.source_size', { n: item.caracteres }) }}<span v-if="item.citada_por.length"> · {{ t('editor.source_cited_by') }} {{ item.citada_por.join(', ') }}</span></v-list-item-subtitle>
          <template #append>
            <v-btn size="small" variant="tonal" class="mr-1" :data-test="`read-source-${item.id}`" @click="read(item.id)">{{ t('editor.read_source') }}</v-btn>
            <v-btn size="small" variant="tonal" class="mr-1" :data-test="`replace-source-${item.id}`" @click="openReplace(item)">{{ t('editor.replace_source') }}</v-btn>
            <v-btn size="small" variant="tonal" color="error" :data-test="`remove-source-${item.id}`" @click="Object.assign(removing, { open: true, item })">{{ t('common.remove') }}</v-btn>
          </template>
        </v-list-item>
        <v-list-item v-if="!sources.length" :title="t('editor.no_sources')" />
      </v-list>
    </v-card>

    <v-card class="pa-4 mb-4">
      <div class="d-flex align-center">
        <h2 class="text-subtitle-1">{{ t('editor.requirements') }} ({{ form.requisitos.length }})</h2><v-spacer />
        <v-btn size="small" variant="tonal" :prepend-icon="mdiPlus" data-test="add-requirement" @click="add('requisitos')">{{ t('editor.add_requirement') }}</v-btn>
      </div>
      <p class="text-body-2 mb-3">{{ t('editor.requirements_note') }}</p>
      <v-alert v-if="problems('requisitos').length" type="error" variant="tonal" density="compact" class="mb-2" :text="t('editor.need_requirement')" />
      <v-card v-for="(item, index) in form.requisitos" :key="index" variant="outlined" class="pa-3 mb-3" :data-test="`requirement-${index}`">
        <div class="d-flex align-center mb-2">
          <strong>{{ t('editor.requirement') }} {{ index + 1 }}</strong><v-spacer />
          <v-btn size="small" variant="text" :icon="mdiArrowUp" :aria-label="t('editor.move_up')" :disabled="index === 0" @click="move('requisitos', index, -1)" />
          <v-btn size="small" variant="text" :icon="mdiArrowDown" :aria-label="t('editor.move_down')" :disabled="index === form.requisitos.length - 1" @click="move('requisitos', index, 1)" />
          <v-btn size="small" variant="text" color="error" :icon="mdiDeleteOutline" :aria-label="t('common.remove')" @click="remove('requisitos', index)" />
        </div>
        <v-row dense>
          <v-col cols="12" md="2"><v-text-field v-model="item.id" density="compact" :name="name(`requisitos/${index}/id`)" :label="t('editor.id')" :error-messages="problems(`requisitos/${index}/id`)" /></v-col>
          <v-col cols="12" md="10"><v-text-field v-model="item.nombre" density="compact" :name="name(`requisitos/${index}/nombre`)" :label="t('editor.name')" :error-messages="problems(`requisitos/${index}/nombre`)" /></v-col>
          <v-col cols="12"><v-textarea v-model="item.descripcion" density="compact" rows="1" auto-grow :name="name(`requisitos/${index}/descripcion`)" :label="t('editor.description')" /></v-col>
          <v-col cols="12"><v-text-field v-model="item.condicion" density="compact" :name="name(`requisitos/${index}/condicion`)" :label="t('editor.condition')" :hint="t('editor.condition_hint')" persistent-hint /></v-col>
          <v-col cols="12"><v-select v-model="item.paso" density="compact" clearable :items="stepChoices" :label="t('editor.requirement_step')" :hint="t('editor.requirement_step_hint')" persistent-hint :error-messages="problems(`requisitos/${index}/paso`)" :data-test="name(`requisitos/${index}/paso`)" /></v-col>
          <v-col cols="12" md="5"><v-select v-model="item.documento.tipo" density="compact" :items="types" :label="t('editor.document_type')" :hint="t('editor.document_type_hint')" persistent-hint :error-messages="problems(`requisitos/${index}/documento/tipo`)" :data-test="name(`requisitos/${index}/documento/tipo`)" /></v-col>
          <v-col cols="12" md="4"><v-select v-model="item.documento.quien_lo_aporta" density="compact" :items="providers" :label="t('editor.provided_by')" :error-messages="problems(`requisitos/${index}/documento/quien_lo_aporta`)" /></v-col>
          <v-col cols="12" md="3"><v-select v-model="item.documento.firma" density="compact" :items="signatures" :label="t('editor.signature')" :hint="t('editor.signature_hint')" persistent-hint :error-messages="problems(`requisitos/${index}/documento/firma`)" /></v-col>
        </v-row>
        <CiteFields :cite="item.cita" :sources="sources" :base="`requisitos/${index}`" :problems="problems" @read="read" />
      </v-card>
    </v-card>

    <v-card class="pa-4 mb-4">
      <div class="d-flex align-center">
        <h2 class="text-subtitle-1">{{ t('editor.steps') }} ({{ form.pasos.length }})</h2><v-spacer />
        <v-btn size="small" variant="tonal" :prepend-icon="mdiPlus" data-test="add-step" @click="add('pasos')">{{ t('editor.add_step') }}</v-btn>
      </div>
      <p class="text-body-2 mb-3">{{ t('editor.steps_note') }}</p>
      <v-card v-for="(item, index) in form.pasos" :key="index" variant="outlined" class="pa-3 mb-3" :data-test="`step-${index}`">
        <div class="d-flex align-center mb-2">
          <strong>{{ t('editor.step') }} {{ index + 1 }}</strong><v-spacer />
          <v-btn size="small" variant="text" :icon="mdiArrowUp" :aria-label="t('editor.move_up')" :disabled="index === 0" @click="move('pasos', index, -1)" />
          <v-btn size="small" variant="text" :icon="mdiArrowDown" :aria-label="t('editor.move_down')" :disabled="index === form.pasos.length - 1" @click="move('pasos', index, 1)" />
          <v-btn size="small" variant="text" color="error" :icon="mdiDeleteOutline" :aria-label="t('common.remove')" @click="remove('pasos', index)" />
        </div>
        <v-row dense>
          <v-col cols="12" md="2"><v-text-field :model-value="item.id" density="compact" :name="name(`pasos/${index}/id`)" @update:model-value="renameStep(item, $event)" :label="t('editor.id')" :error-messages="problems(`pasos/${index}/id`)" /></v-col>
          <v-col cols="12" md="10"><v-text-field v-model="item.nombre" density="compact" :name="name(`pasos/${index}/nombre`)" :label="t('editor.name')" :error-messages="problems(`pasos/${index}/nombre`)" /></v-col>
          <v-col cols="12" md="7"><v-combobox v-model="item.quien" density="compact" :items="actors" :name="name(`pasos/${index}/quien`)" :label="t('editor.who')" :hint="t('editor.who_hint')" persistent-hint :error-messages="problems(`pasos/${index}/quien`)" /></v-col>
          <v-col cols="12" md="5"><v-text-field v-model="item.plazo" density="compact" :name="name(`pasos/${index}/plazo`)" :label="t('editor.deadline')" :hint="t('editor.deadline_hint')" persistent-hint /></v-col>
        </v-row>
        <div class="text-body-2 mb-1" :data-test="`step-${index}-requirements`">
          <span class="text-medium-emphasis">{{ t('editor.step_requirements') }}</span>
          <v-chip v-for="requirement in askedIn(item)" :key="requirement.id" size="small" class="ml-1">{{ requirement.id }} · {{ requirement.nombre }}</v-chip>
          <span v-if="!askedIn(item).length" class="ml-1">{{ t('editor.step_no_requirements') }}</span>
        </div>
        <CiteFields :cite="item.cita" :sources="sources" :base="`pasos/${index}`" :problems="problems" optional @read="read" />
      </v-card>
    </v-card>

    <v-card class="pa-4 mb-4">
      <div class="d-flex align-center">
        <h2 class="text-subtitle-1">{{ t('editor.forbidden') }} ({{ form.no_se_puede_exigir.length }})</h2><v-spacer />
        <v-btn size="small" variant="tonal" :prepend-icon="mdiPlus" @click="add('no_se_puede_exigir')">{{ t('editor.add_forbidden') }}</v-btn>
      </div>
      <p class="text-body-2 mb-3">{{ t('editor.forbidden_note') }}</p>
      <v-card v-for="(item, index) in form.no_se_puede_exigir" :key="index" variant="outlined" class="pa-3 mb-3" :data-test="`forbidden-${index}`">
        <div class="d-flex align-center mb-2">
          <strong>{{ t('editor.forbidden_item') }} {{ index + 1 }}</strong><v-spacer />
          <v-btn size="small" variant="text" color="error" :icon="mdiDeleteOutline" :aria-label="t('common.remove')" @click="remove('no_se_puede_exigir', index)" />
        </div>
        <v-text-field v-model="item.nombre" density="compact" :name="name(`no_se_puede_exigir/${index}/nombre`)" :label="t('editor.name')" :error-messages="problems(`no_se_puede_exigir/${index}/nombre`)" />
        <CiteFields :cite="item.cita" :sources="sources" :base="`no_se_puede_exigir/${index}`" :problems="problems" @read="read" />
      </v-card>
    </v-card>

    <v-card class="pa-4 mb-4">
      <div class="d-flex align-center">
        <h2 class="text-subtitle-1">{{ t('editor.gaps') }} ({{ form.vacios.length }})</h2><v-spacer />
        <v-btn size="small" variant="tonal" :prepend-icon="mdiPlus" @click="add('vacios')">{{ t('editor.add_gap') }}</v-btn>
      </div>
      <p class="text-body-2 mb-3">{{ t('editor.gaps_note') }}</p>
      <v-card v-for="(item, index) in form.vacios" :key="index" variant="outlined" class="pa-3 mb-3" :data-test="`gap-${index}`">
        <div class="d-flex align-center mb-2">
          <strong>{{ t('editor.gap') }} {{ index + 1 }}</strong><v-spacer />
          <v-btn size="small" variant="text" color="error" :icon="mdiDeleteOutline" :aria-label="t('common.remove')" @click="remove('vacios', index)" />
        </div>
        <v-text-field v-model="item.asunto" density="compact" :name="name(`vacios/${index}/asunto`)" :label="t('editor.gap_subject')" :error-messages="problems(`vacios/${index}/asunto`)" />
        <v-textarea v-model="item.explicacion" density="compact" rows="1" auto-grow :name="name(`vacios/${index}/explicacion`)" :label="t('editor.gap_explanation')" :error-messages="problems(`vacios/${index}/explicacion`)" />
      </v-card>
    </v-card>

    <v-expansion-panels class="mb-4">
      <v-expansion-panel :title="t('editor.as_data')" data-test="as-data">
        <v-expansion-panel-text><pre class="text-caption" style="white-space: pre-wrap" data-test="as-data-text">{{ asData }}</pre></v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>

    <v-alert v-if="incomplete.length" type="error" variant="tonal" density="compact" class="mb-3 text-body-2" data-test="incomplete" :text="t('editor.incomplete', { n: incomplete.length })" />
    <div class="d-flex align-center mb-8">
      <v-spacer />
      <v-btn variant="text" to="/administracion/procedimientos" class="mr-2">{{ t('common.cancel') }}</v-btn>
      <v-btn variant="tonal" color="primary" class="mr-2" :loading="busy" :disabled="!!incomplete.length" data-test="save-draft" @click="save(false)">{{ t('editor.save_draft') }}</v-btn>
      <v-btn variant="flat" color="primary" :loading="busy" :disabled="!!incomplete.length" data-test="save-publish" @click="save(true)">{{ t('editor.save_publish') }}</v-btn>
    </div>
  </template>

  <v-dialog v-model="reading.open" max-width="900">
    <v-card v-if="reading.data" :title="reading.data.titulo" :subtitle="reading.data.cita">
      <v-card-text>
        <a v-if="reading.data.url" :href="reading.data.url" target="_blank" rel="noopener">{{ reading.data.url }}</a>
        <pre class="text-body-2 mt-3" style="white-space: pre-wrap; font-family: inherit" data-test="source-text">{{ reading.data.texto }}</pre>
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn variant="text" @click="reading.open = false">{{ t('common.close') }}</v-btn></v-card-actions>
    </v-card>
  </v-dialog>

  <v-dialog v-model="adding.open" max-width="760">
    <v-card :title="adding.replacing ? t('editor.replace_source_title') : t('editor.add_source')">
      <v-card-text>
        <v-alert v-if="adding.replacing" type="warning" variant="tonal" density="compact" class="mb-3 text-body-2" :text="t('editor.replace_note')" />
        <v-text-field v-model="adding.id" name="source-id" :label="t('editor.source_id')" :readonly="!!adding.replacing" />
        <v-text-field v-model="adding.titulo" name="source-title" :label="t('editor.source_title')" />
        <v-text-field v-model="adding.cita" name="source-citation" :label="t('editor.source_citation')" />
        <v-text-field v-model="adding.url" name="source-url" :label="t('editor.source_url')" />
        <v-textarea v-model="adding.texto" name="source-text" :label="t('editor.source_text')" rows="8" />
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn variant="text" @click="adding.open = false">{{ t('common.cancel') }}</v-btn><v-btn color="primary" variant="flat" data-test="save-source" @click="saveSource">{{ adding.replacing ? t('editor.replace_source') : t('common.add') }}</v-btn></v-card-actions>
    </v-card>
  </v-dialog>

  <v-dialog v-model="removing.open" max-width="620">
    <v-card v-if="removing.item" :title="t('editor.remove_source_title')" :subtitle="removing.item.titulo">
      <v-card-text class="text-body-2">
        <p>{{ t('editor.remove_note') }}</p>
        <p v-if="usedHere(removing.item.id).length" class="mt-2"><strong>{{ t('editor.remove_used_here', { n: usedHere(removing.item.id).length }) }}</strong></p>
        <p v-if="removing.item.citada_por.length" class="mt-2">{{ t('editor.remove_cited_by') }} {{ removing.item.citada_por.join(', ') }}.</p>
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn variant="text" @click="removing.open = false">{{ t('common.cancel') }}</v-btn><v-btn color="error" variant="flat" data-test="confirm-remove-source" @click="removeSource">{{ t('common.remove') }}</v-btn></v-card-actions>
    </v-card>
  </v-dialog>
</template>
