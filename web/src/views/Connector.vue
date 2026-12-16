<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { say, fail } from '../session'
import { t, when, list } from '../i18n'

const state = ref(null)
const name = ref('')
const code = ref('')
const busy = ref(false)
const can = list('connector.can')
const cannot = list('connector.cannot')

async function refresh() {
  try { state.value = await api.get('/api/connector') } catch (error) { fail(error) }
}
async function create() {
  busy.value = true
  try {
    const created = await api.post('/api/connector', { nombre: name.value })
    code.value = created.codigo
    state.value = created
    name.value = ''
  } catch (error) { fail(error) } finally { busy.value = false }
}
async function revoke(connection) {
  try {
    await api.post(`/api/connector/${connection.id}/revoke`)
    say(t('connector.revoked'))
    await refresh()
  } catch (error) { fail(error) }
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); say(t('common.copied')) } catch (error) { /* shown on screen anyway */ }
}
onMounted(refresh)
</script>

<template>
  <h1 class="text-h5 mb-2">{{ t('connector.title') }}</h1>
  <p class="text-body-2 mb-4">{{ t('connector.intro') }}</p>
  <template v-if="state">
    <v-alert v-if="!state.habilitado" type="warning" variant="tonal" class="mb-4" :text="t('connector.disabled')" data-test="connector-disabled" />
    <v-row>
      <v-col cols="12" md="7">
        <v-card class="pa-4 mb-4">
          <h2 class="text-subtitle-1 mb-2">{{ t('connector.address') }}</h2>
          <div class="d-flex align-center"><code class="text-body-1" data-test="connector-url">{{ state.direccion }}</code><v-btn size="small" variant="text" class="ml-2" @click="copy(state.direccion)">{{ t('common.copy') }}</v-btn></div>
          <p class="text-body-2 mt-3">{{ t('connector.oauth_note') }}</p>
          <v-divider class="my-4" />
          <h2 class="text-subtitle-1 mb-2">{{ t('connector.code_title') }}</h2>
          <p class="text-body-2 mb-3">{{ t('connector.code_note') }}</p>
          <div class="d-flex">
            <v-text-field v-model="name" :label="t('connector.name')" hide-details class="mr-2" name="connection-name" />
            <v-btn height="48" color="primary" variant="flat" :loading="busy" :disabled="!state.habilitado" data-test="create-code" @click="create">{{ t('connector.create') }}</v-btn>
          </div>
          <v-alert v-if="code" type="success" variant="tonal" class="mt-3">
            <p class="text-body-2">{{ t('connector.code_once') }}</p>
            <code data-test="connection-code" style="word-break: break-all">{{ code }}</code>
            <v-btn size="small" variant="text" class="ml-2" @click="copy(code)">{{ t('common.copy') }}</v-btn>
            <p class="text-body-2 mt-2">{{ t('connector.claude_code') }}</p>
            <pre class="text-caption" style="white-space: pre-wrap; word-break: break-all">claude mcp add --transport http gestor {{ state.direccion }} --header "Authorization: Bearer {{ code }}"</pre>
          </v-alert>
        </v-card>
        <v-card>
          <v-card-title class="text-subtitle-1">{{ t('connector.connections') }}</v-card-title>
          <v-table density="compact">
            <thead><tr><th>{{ t('connector.name') }}</th><th>{{ t('connector.created') }}</th><th>{{ t('connector.last_use') }}</th><th /></tr></thead>
            <tbody>
              <tr v-for="connection in state.conexiones" :key="connection.id">
                <td>{{ connection.nombre }}</td><td class="num">{{ when(connection.creado) }}</td><td>{{ connection.ultimo_uso ? when(connection.ultimo_uso) : t('connector.never') }}</td>
                <td class="text-right"><v-chip v-if="connection.revocado" size="x-small" color="error">{{ t('connector.revoked_chip') }}</v-chip><v-btn v-else size="small" color="error" @click="revoke(connection)">{{ t('connector.revoke') }}</v-btn></td>
              </tr>
              <tr v-if="!state.conexiones.length"><td colspan="4" class="text-medium-emphasis">{{ t('connector.none') }}</td></tr>
            </tbody>
          </v-table>
        </v-card>
      </v-col>
      <v-col cols="12" md="5">
        <v-card class="pa-4">
          <h2 class="text-subtitle-1">{{ t('connector.can_title') }}</h2>
          <ul class="ml-5 mb-3 text-body-2"><li v-for="line in can" :key="line">{{ line }}</li></ul>
          <h2 class="text-subtitle-1">{{ t('connector.cannot_title') }}</h2>
          <ul class="ml-5 mb-3 text-body-2"><li v-for="line in cannot" :key="line">{{ line }}</li></ul>
          <p class="text-body-2">{{ t('connector.model_note') }}</p>
        </v-card>
      </v-col>
    </v-row>
  </template>
</template>
