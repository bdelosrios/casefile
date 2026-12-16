<script setup>
import { onMounted, reactive, ref } from 'vue'
import { mdiPlus } from '@mdi/js'
import { api } from '../api'
import { say, fail } from '../session'
import { t, when } from '../i18n'

// One section of the administration at a time; the menu chooses which.
const props = defineProps({ section: { type: String, default: 'usuarios' } })
const titles = { usuarios: 'admin.users', procedimientos: 'admin.procedures', unidades: 'admin.units', asistentes: 'admin.connector', bitacora: 'admin.log' }
const data = ref(null)
const connector = ref(null)
const procedures = ref([])
const adding = ref(false)
const unit = ref('')
const blank = () => ({ username: '', name: '', person_id: '', password: '', role: 'official', units: [] })
const form = reactive(blank())

async function refresh() {
  try {
    data.value = await api.get('/api/admin/users')
    connector.value = await api.get('/api/admin/connector')
    procedures.value = (await api.get('/api/procedures')).procedimientos
  } catch (error) { fail(error) }
}
async function run(action, message) {
  try { await action(); if (message) say(message); await refresh() } catch (error) { fail(error) }
}
const create = () => run(async () => { await api.post('/api/admin/users', form); adding.value = false; Object.assign(form, blank()) }, t('admin.user_created'))
const update = (user, change) => run(() => api.post(`/api/admin/users/${user.id}`, change))
const addUnit = () => run(async () => { await api.post('/api/admin/units', { name: unit.value }); unit.value = '' })
const setConnector = (enabled) => run(() => api.post('/api/admin/connector', { habilitado: enabled }), t('admin.saved'))
const cut = (connection) => run(() => api.post('/api/admin/connector', { revocar: connection.id }), t('connector.revoked'))
onMounted(refresh)
</script>

<template>
  <div class="text-caption mb-1">{{ t('admin.title') }}</div>
  <div class="page-head mb-3">
    <h1 class="text-h5" data-test="admin-section">{{ t(titles[section]) }}</h1>
    <v-spacer />
    <v-btn v-if="section === 'usuarios'" color="primary" variant="flat" :prepend-icon="mdiPlus" data-test="new-user" @click="adding = true">{{ t('admin.new_user') }}</v-btn>
    <v-btn v-if="section === 'procedimientos'" color="primary" variant="flat" :prepend-icon="mdiPlus" data-test="new-procedure" to="/administracion/procedimientos/nuevo">{{ t('admin.new_procedure') }}</v-btn>
  </div>
  <v-alert type="info" variant="tonal" density="compact" class="mb-4 text-body-2" :text="t('admin.note')" />
  <template v-if="data && connector">
    <v-card v-if="section === 'usuarios'">
      <v-table>
        <thead><tr><th>{{ t('login.username') }}</th><th>{{ t('admin.name') }}</th><th>{{ t('admin.role') }}</th><th>{{ t('admin.units') }}</th><th>{{ t('admin.active') }}</th></tr></thead>
        <tbody>
          <tr v-for="user in data.users" :key="user.id">
            <td>{{ user.username }}</td><td>{{ user.name }}</td><td>{{ t('admin.role_' + user.role) }}</td>
            <td style="min-width: 260px"><v-select v-if="user.role === 'official'" :model-value="user.units.map((u) => u.id)" :items="data.units" item-title="name" item-value="id" multiple chips density="compact" hide-details variant="plain" @update:model-value="update(user, { units: $event })" /></td>
            <td><v-switch :model-value="user.active" color="primary" density="compact" hide-details @update:model-value="update(user, { active: $event })" /></td>
          </tr>
        </tbody>
      </v-table>
    </v-card>

    <template v-if="section === 'procedimientos'">
      <p class="text-body-2 text-medium-emphasis mb-3">{{ t('admin.procedures_note') }}</p>
      <v-card data-test="admin-procedures">
        <v-list lines="two">
          <v-list-item v-for="procedure in procedures" :key="procedure.codigo" :title="`${procedure.nombre} (${procedure.codigo})`" :data-test="`procedure-${procedure.codigo}`">
            <v-list-item-subtitle>
              {{ procedure.publicada ? t('admin.published_version', { n: procedure.publicada }) : t('admin.no_published') }} · {{ t('admin.latest_version', { n: Math.max(...procedure.versiones.map((v) => v.version)) }) }}
            </v-list-item-subtitle>
            <template #append><v-chip v-if="procedure.citas_por_revisar" size="small" color="warning" class="mr-2" :data-test="`stale-${procedure.codigo}`">{{ t('admin.stale_quotes', { n: procedure.citas_por_revisar }) }}</v-chip><v-btn size="small" variant="tonal" :data-test="`edit-procedure-${procedure.codigo}`" :to="`/administracion/procedimientos/${encodeURIComponent(procedure.codigo)}`">{{ t('admin.edit') }}</v-btn></template>
          </v-list-item>
          <v-list-item v-if="!procedures.length" :title="t('admin.no_procedures')" />
        </v-list>
      </v-card>
    </template>

    <v-card v-if="section === 'unidades'" class="pa-5" max-width="640">
      <v-chip v-for="item in data.units" :key="item.id" class="mr-2 mb-2">{{ item.name }}</v-chip>
      <div class="d-flex mt-3"><v-text-field v-model="unit" :label="t('admin.new_unit')" hide-details class="mr-2" /><v-btn height="48" :disabled="!unit" @click="addUnit">{{ t('common.add') }}</v-btn></div>
    </v-card>

    <v-card v-if="section === 'asistentes'" class="pa-5" max-width="760">
      <p class="text-body-2">{{ t('admin.connector_note') }}</p>
      <v-switch :model-value="connector.habilitado" color="primary" :label="connector.habilitado ? t('admin.connector_on') : t('admin.connector_off')" hide-details data-test="connector-switch" @update:model-value="setConnector($event)" />
      <code class="text-caption">{{ connector.direccion }}</code>
      <v-list lines="two" class="mt-2">
        <v-list-item v-for="connection in connector.conexiones" :key="connection.id" :title="`${connection.usuario} · ${connection.nombre}`" :subtitle="connection.revocado ? t('connector.revoked_chip') : (connection.ultimo_uso ? when(connection.ultimo_uso) : t('connector.never'))">
          <template v-if="!connection.revocado" #append><v-btn size="small" color="error" @click="cut(connection)">{{ t('connector.revoke') }}</v-btn></template>
        </v-list-item>
      </v-list>
    </v-card>

    <v-card v-if="section === 'bitacora'">
      <v-table>
        <thead><tr><th>{{ t('registers.when') }}</th><th>{{ t('registers.who') }}</th><th>{{ t('registers.action') }}</th><th>{{ t('admin.detail') }}</th></tr></thead>
        <tbody>
          <tr v-for="(entry, index) in data.log" :key="index"><td class="num">{{ when(entry.at) }}</td><td>{{ entry.actor }}</td><td>{{ t('admin_action.' + entry.action) }}</td><td class="text-caption" style="overflow-wrap: anywhere">{{ JSON.stringify(entry.detail) }}</td></tr>
          <tr v-if="!data.log.length"><td colspan="4" class="text-medium-emphasis">{{ t('admin.log_empty') }}</td></tr>
        </tbody>
      </v-table>
    </v-card>
  </template>

  <v-dialog v-model="adding" max-width="560">
    <v-card :title="t('admin.new_user')">
      <v-card-text>
        <v-text-field v-model="form.username" :label="t('login.username')" />
        <v-text-field v-model="form.name" :label="t('admin.name')" />
        <v-text-field v-model="form.person_id" :label="t('concern.identifier')" :hint="t('admin.identifier_hint')" persistent-hint class="mb-2" />
        <v-text-field v-model="form.password" type="password" :label="t('login.password')" autocomplete="new-password" />
        <v-select v-model="form.role" :items="[{ value: 'official', title: t('admin.role_official') }, { value: 'admin', title: t('admin.role_admin') }]" :label="t('admin.role')" />
        <v-select v-if="form.role === 'official' && data" v-model="form.units" :items="data.units" item-title="name" item-value="id" multiple chips :label="t('admin.units')" />
      </v-card-text>
      <v-card-actions><v-spacer /><v-btn variant="text" @click="adding = false">{{ t('common.cancel') }}</v-btn><v-btn color="primary" variant="flat" @click="create">{{ t('common.create') }}</v-btn></v-card-actions>
    </v-card>
  </v-dialog>
</template>
