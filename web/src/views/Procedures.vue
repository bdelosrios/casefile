<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { say, fail } from '../session'
import { t, when } from '../i18n'

const procedures = ref([])
const sources = ref([])
const shown = ref(null)
const source = reactive({ open: false, data: null })
const busy = ref(false)

async function refresh() {
  try {
    procedures.value = (await api.get('/api/procedures')).procedimientos
    sources.value = (await api.get('/api/legal-sources')).fuentes
  } catch (error) { fail(error) }
}
async function show(code, version) {
  try { shown.value = await api.get(`/api/procedures/${encodeURIComponent(code)}/versions/${version}`) } catch (error) { fail(error) }
}
async function publish() {
  busy.value = true
  try {
    shown.value = await api.post(`/api/procedures/${encodeURIComponent(shown.value.codigo)}/versions/${shown.value.version}/publish`)
    say(t('procedures.published_now'))
    await refresh()
  } catch (error) { fail(error) } finally { busy.value = false }
}
async function read(key) {
  try { Object.assign(source, { open: true, data: await api.get(`/api/legal-sources/${key}`) }) } catch (error) { fail(error) }
}
function author(actor) {
  return actor ? `${actor.nombre} · ${t('actor.' + actor.tipo)}` : ''
}
onMounted(refresh)
</script>

<template>
  <h1 class="text-h5 mb-2">{{ t('procedures.title') }}</h1>
  <p class="text-body-2 mb-4">{{ t('procedures.intro') }}</p>
  <v-row>
    <v-col cols="12" md="4">
      <v-card class="mb-4">
        <v-card-title class="text-subtitle-1">{{ t('procedures.list') }}</v-card-title>
        <v-list density="compact">
          <template v-for="procedure in procedures" :key="procedure.codigo">
            <v-list-subheader>{{ procedure.nombre }} <span class="text-caption">({{ procedure.codigo }})</span></v-list-subheader>
            <v-list-item v-for="version in procedure.versiones" :key="version.version" :data-test="`version-${procedure.codigo}-${version.version}`" @click="show(procedure.codigo, version.version)">
              <v-list-item-title>{{ t('procedures.version') }} {{ version.version }}
                <v-chip size="x-small" class="ml-2" :color="version.estado === 'published' ? 'success' : 'warning'">{{ t('procedures.' + version.estado) }}</v-chip>
                <v-chip v-if="version.rechazados" size="x-small" class="ml-1" color="error">{{ t('procedures.rejected_count', { n: version.rechazados }) }}</v-chip>
              </v-list-item-title>
              <v-list-item-subtitle>{{ author(version.propuesto_por) }}</v-list-item-subtitle>
            </v-list-item>
          </template>
          <v-list-item v-if="!procedures.length" :title="t('procedures.empty')" />
        </v-list>
      </v-card>
      <v-card>
        <v-card-title class="text-subtitle-1">{{ t('procedures.sources') }}</v-card-title>
        <v-list density="compact" lines="two">
          <v-list-item v-for="item in sources" :key="item.id" :title="item.titulo" :subtitle="item.cita" :data-test="`source-${item.id}`" @click="read(item.id)" />
        </v-list>
      </v-card>
    </v-col>
    <v-col cols="12" md="8">
      <v-alert v-if="!shown" type="info" variant="tonal" :text="t('procedures.pick')" />
      <v-card v-else class="pa-4" data-test="procedure-detail">
        <div class="d-flex align-center mb-2">
          <h2 class="text-h6">{{ shown.nombre }}</h2>
          <v-chip size="small" class="ml-3" :color="shown.estado === 'published' ? 'success' : 'warning'">{{ t('procedures.' + shown.estado) }}</v-chip>
          <v-spacer />
          <v-btn v-if="shown.estado === 'draft'" color="primary" variant="flat" :loading="busy" data-test="publish" @click="publish">{{ t('procedures.publish') }}</v-btn>
        </div>
        <p class="text-body-2">{{ shown.procedimiento.resumen }}</p>
        <p class="text-caption mb-3">{{ t('procedures.proposed_by') }} {{ author(shown.propuesto_por) }}<span v-if="shown.publicado_por"> · {{ t('procedures.published_by') }} {{ shown.publicado_por.nombre }}, {{ when(shown.publicado_en) }}</span></p>
        <v-alert v-if="shown.estado === 'draft'" type="warning" variant="tonal" density="compact" class="mb-3 text-body-2" :text="t('procedures.draft_note')" />

        <template v-if="shown.rechazados.length">
          <h3 class="text-subtitle-1 text-error">{{ t('procedures.rejected') }}</h3>
          <p class="text-caption mb-1">{{ t('procedures.rejected_note') }}</p>
          <v-card v-for="entry in shown.rechazados" :key="entry.elemento" variant="outlined" color="error" class="mb-2 pa-3 text-body-2">
            <strong>{{ entry.elemento }}</strong> · {{ t('procedures.reason_' + entry.motivo) }}
            <div>«{{ entry.cita.texto }}» <span class="text-caption">({{ entry.cita.fuente }})</span></div>
          </v-card>
        </template>

        <v-alert v-if="shown.citas_por_revisar.length" type="warning" variant="tonal" density="compact" class="mb-3 text-body-2" data-test="stale-quotes" :text="t('procedures.stale', { n: shown.citas_por_revisar.length })" />
        <h3 class="text-subtitle-1 mt-3">{{ t('procedures.requirements') }}</h3>
        <v-card v-for="(requirement, index) in shown.procedimiento.requisitos" :key="requirement.id" variant="outlined" class="mb-2 pa-3">
          <strong>{{ requirement.id }}. {{ requirement.nombre }}</strong>
          <span v-if="requirement.condicion" class="text-body-2"> · {{ t('procedures.only_if') }} {{ requirement.condicion }}</span>
          <p v-if="requirement.descripcion" class="text-body-2">{{ requirement.descripcion }}</p>
          <blockquote class="quote text-body-2 mt-2">«{{ requirement.cita.texto }}»
            <div class="text-caption text-medium-emphasis">{{ requirement.cita.fuente }}<span v-if="requirement.cita.articulo">, {{ t('checklist.article') }} {{ requirement.cita.articulo }}</span> · {{ shown.citas_por_revisar.some((place) => place.startsWith(`requisitos/${index}/`)) ? t('checklist.unverified') : t('checklist.verified') }}</div>
          </blockquote>
        </v-card>

        <template v-if="shown.procedimiento.pasos?.length">
          <h3 class="text-subtitle-1 mt-3">{{ t('procedures.steps') }}</h3>
          <ol class="ml-6 text-body-2"><li v-for="step in shown.procedimiento.pasos" :key="step.id">{{ step.nombre }} <span class="text-medium-emphasis">({{ step.quien }})</span><span v-if="shown.procedimiento.requisitos.some((r) => r.paso === step.id)" class="text-medium-emphasis"> · {{ t('procedures.step_requirements') }} {{ shown.procedimiento.requisitos.filter((r) => r.paso === step.id).map((r) => r.id).join(', ') }}</span></li></ol>
        </template>
        <template v-if="shown.procedimiento.no_se_puede_exigir?.length">
          <h3 class="text-subtitle-1 mt-3">{{ t('checklist.cannot_demand') }}</h3>
          <ul class="ml-6 text-body-2"><li v-for="entry in shown.procedimiento.no_se_puede_exigir" :key="entry.nombre">{{ entry.nombre }}</li></ul>
        </template>
        <template v-if="shown.procedimiento.vacios?.length">
          <h3 class="text-subtitle-1 mt-3">{{ t('checklist.gaps') }}</h3>
          <ul class="ml-6 text-body-2"><li v-for="gap in shown.procedimiento.vacios" :key="gap.asunto"><strong>{{ gap.asunto }}:</strong> {{ gap.explicacion }}</li></ul>
        </template>
      </v-card>
    </v-col>
  </v-row>

  <v-dialog v-model="source.open" max-width="900">
    <v-card v-if="source.data" :title="source.data.titulo" :subtitle="source.data.cita">
      <v-card-text>
        <a v-if="source.data.url" :href="source.data.url" target="_blank" rel="noopener">{{ source.data.url }}</a>
        <pre class="text-body-2 mt-3" style="white-space: pre-wrap; font-family: inherit">{{ source.data.texto }}</pre>
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn variant="text" @click="source.open = false">{{ t('common.close') }}</v-btn></v-card-actions>
    </v-card>
  </v-dialog>
</template>
