<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { mdiPlus, mdiImport } from '@mdi/js'
import { api } from '../api'
import { session, say, fail } from '../session'
import { t, when } from '../i18n'
import ConcernInput from '../components/ConcernInput.vue'

const router = useRouter()
const items = ref([])
const procedures = ref([])
const creating = ref(false)
const importing = ref(false)
const busy = ref(false)
const form = reactive({ unit: null, procedure: null, subject: '', concern: { nadie_en_particular: false, personas: [] } })
const upload = reactive({ unit: null, file: null })

async function refresh() {
  try {
    items.value = (await api.get('/api/case-files')).case_files
    procedures.value = (await api.get('/api/procedures')).procedimientos.filter((p) => p.publicada)
  } catch (error) { fail(error) }
}
async function open() {
  // The form can be opened before the first load has answered: wait for the
  // procedures, or the case file would be created without one.
  if (!procedures.value.length) await refresh()
  form.unit = session.user.units[0] && session.user.units[0].id
  form.procedure = procedures.value[0] ? procedures.value[0].codigo : null
  creating.value = true
}
async function create() {
  busy.value = true
  try {
    const procedure = procedures.value.find((p) => p.codigo === form.procedure)
    const created = await api.post('/api/case-files', {
      unit: form.unit, subject: form.subject, concern: form.concern,
      procedure_code: procedure ? procedure.codigo : 'SIN-PROCEDIMIENTO',
      procedure_name: procedure ? procedure.nombre : t('case_files.no_procedure'),
      procedure_version: procedure ? String(procedure.publicada) : '',
    })
    creating.value = false
    router.push({ name: 'case-file', params: { uid: created.uid } })
  } catch (error) { fail(error) } finally { busy.value = false }
}
async function bringIn() {
  busy.value = true
  try {
    const data = new FormData()
    data.append('unit', upload.unit)
    data.append('file', Array.isArray(upload.file) ? upload.file[0] : upload.file)
    const created = await api.upload('/api/import', data)
    importing.value = false
    say(t('case_files.imported'))
    router.push({ name: 'case-file', params: { uid: created.uid } })
  } catch (error) { fail(error) } finally { busy.value = false }
}
onMounted(refresh)
</script>

<template>
  <div class="page-head mb-4">
    <h1 class="text-h5">{{ t('case_files.title') }}</h1>
    <v-spacer />
    <v-btn :prepend-icon="mdiImport" data-test="import" @click="upload.unit = session.user.units[0]?.id; importing = true">{{ t('case_files.import') }}</v-btn>
    <v-btn color="primary" variant="flat" :prepend-icon="mdiPlus" data-test="new-case-file" @click="open">{{ t('case_files.new') }}</v-btn>
  </div>
  <v-card>
    <v-table>
      <thead><tr>
        <th>{{ t('case_files.number') }}</th><th>{{ t('case_files.subject') }}</th><th>{{ t('case_files.procedure') }}</th>
        <th>{{ t('case_files.unit') }}</th><th>{{ t('case_files.concerns') }}</th><th>{{ t('case_files.created') }}</th><th>{{ t('case_files.documents') }}</th>
      </tr></thead>
      <tbody>
        <tr v-for="item in items" :key="item.uid" style="cursor: pointer" :data-test="`row-${item.iuie}`" @click="router.push({ name: 'case-file', params: { uid: item.uid } })">
          <td class="num font-weight-medium">{{ item.iuie }}</td><td>{{ item.subject }}</td><td>{{ item.procedure.name }}</td><td>{{ item.unit.name }}</td>
          <td>{{ item.concern.nadie_en_particular ? t('concern.nobody_short') : item.concern.personas.map((p) => p.nombre).join(', ') }}</td>
          <td class="num">{{ when(item.created_at) }}</td><td class="num">{{ item.documents }}</td>
        </tr>
        <tr v-if="!items.length"><td colspan="7" class="text-medium-emphasis py-8 text-center">{{ t('case_files.empty') }}</td></tr>
      </tbody>
    </v-table>
  </v-card>

  <v-dialog v-model="creating" max-width="760">
    <v-card :title="t('case_files.new')">
      <v-card-text>
        <v-select v-model="form.unit" :items="session.user.units" item-title="name" item-value="id" :label="t('case_files.unit')" />
        <v-select v-model="form.procedure" :items="procedures" item-title="nombre" item-value="codigo" :label="t('case_files.procedure')" :hint="t('case_files.procedure_hint')" persistent-hint clearable class="mb-3" />
        <v-text-field v-model="form.subject" :label="t('case_files.subject')" name="subject" />
        <ConcernInput v-model="form.concern" />
      </v-card-text>
      <v-card-actions>
        <v-spacer /><v-btn variant="text" @click="creating = false">{{ t('common.cancel') }}</v-btn>
        <v-btn color="primary" variant="flat" :loading="busy" data-test="create" @click="create">{{ t('common.create') }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>

  <v-dialog v-model="importing" max-width="560">
    <v-card :title="t('case_files.import')">
      <v-card-text>
        <p class="text-body-2 mb-3">{{ t('case_files.import_note') }}</p>
        <v-select v-model="upload.unit" :items="session.user.units" item-title="name" item-value="id" :label="t('case_files.unit')" />
        <v-file-input v-model="upload.file" accept=".zip,application/zip" :label="t('case_files.package')" variant="outlined" density="comfortable" />
      </v-card-text>
      <v-card-actions>
        <v-spacer /><v-btn variant="text" @click="importing = false">{{ t('common.cancel') }}</v-btn>
        <v-btn color="primary" variant="flat" :loading="busy" :disabled="!upload.file" @click="bringIn">{{ t('case_files.import') }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
