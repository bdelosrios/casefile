<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { mdiArrowLeft, mdiClose } from '@mdi/js'
import { api } from '../api'
import { session, say, fail, load } from '../session'
import { t } from '../i18n'
import PdfPages from '../components/PdfPages.vue'

const props = defineProps({ uid: { type: String, required: true }, document: { type: String, required: true } })
const router = useRouter()
const item = ref(null)
const data = ref(null)
const people = ref([])
const slots = reactive([])
const active = ref(0)
const chosen = ref(null)
const password = ref('')
const busy = ref(false)
const base = computed(() => `/api/case-files/${props.uid}/documents/${props.document}`)
const placing = computed(() => item.value && item.value.state === 'borrador')
const mine = computed(() => item.value && item.value.slots.find((slot) => slot.yours))
const advanced = computed(() => item.value && item.value.required_signature === 'avanzada')

const marks = computed(() => {
  if (!item.value) return []
  if (placing.value) {
    return slots.filter((slot) => slot.page).map((slot, index) => ({ ...slot, label: `${index + 1}. ${slot.name}`, mine: index === active.value }))
  }
  return item.value.slots.map((slot) => ({ page: slot.page, x: slot.x, y: slot.y, width: slot.width, height: slot.height,
    label: `${slot.order}. ${slot.signer}`, done: Boolean(slot.signed_at), mine: slot.yours }))
})

async function refresh() {
  try {
    const whole = await api.get(`/api/case-files/${props.uid}`)
    item.value = whole.documents.find((document) => document.uid === props.document)
    data.value = await api.bytes(`${base.value}/content?purpose=${encodeURIComponent(t('sign.purpose'))}`)
    if (placing.value) people.value = (await api.get('/api/people')).people
  } catch (error) { fail(error) }
}
function addSigner() {
  const person = people.value.find((p) => p.id === chosen.value)
  if (!person || slots.some((slot) => slot.signer === person.id)) return
  slots.push({ signer: person.id, name: person.name, page: 0, x: 0, y: 0, width: 200, height: 60 })
  active.value = slots.length - 1
  chosen.value = null
}
function place(point) {
  const slot = slots[active.value]
  if (!slot) return
  Object.assign(slot, { page: point.page, x: Math.max(0, Math.round(point.x - slot.width / 2)), y: Math.max(0, Math.round(point.y - slot.height / 2)) })
  const next = slots.findIndex((other) => !other.page)
  if (next >= 0) active.value = next
}
async function send() {
  busy.value = true
  try {
    await api.post(`${base.value}/put-to-signature`, { kind: item.value.required_signature,
      slots: slots.map(({ signer, page, x, y, width, height }) => ({ signer, page, x, y, width, height })) })
    say(t('sign.sent'))
    await refresh()
  } catch (error) { fail(error) } finally { busy.value = false }
}
async function sign() {
  busy.value = true
  try {
    if (password.value) await api.post('/api/confirm-password', { password: password.value })
    await api.post(`${base.value}/sign`)
    password.value = ''
    say(t('sign.signed'))
    await load()
    await refresh()
  } catch (error) { fail(error) } finally { busy.value = false }
}
const needsPassword = computed(() => Date.now() / 1000 > session.canSignUntil - 5)
onMounted(refresh)
</script>

<template>
  <div v-if="item">
    <div class="d-flex align-center mb-3">
      <v-btn :icon="mdiArrowLeft" variant="text" :aria-label="t('common.back')" @click="router.push({ name: 'case-file', params: { uid } })" />
      <h1 class="text-h6 ml-2">{{ item.title }}</h1>
      <v-chip class="ml-3" size="small" :color="item.state === 'firmado' ? 'success' : 'primary'" data-test="document-state">{{ t(`state.${item.state}`) }}</v-chip>
    </div>
    <v-row>
      <v-col cols="12" md="8">
        <PdfPages :data="data" :marks="marks" :placing="placing && slots.length > 0" @place="place" />
      </v-col>
      <v-col cols="12" md="4">
        <v-card class="pa-4">
          <p class="text-subtitle-2 mb-2">{{ t('sign.kind') }}</p>
          <v-radio-group :model-value="item.required_signature" disabled hide-details density="compact">
            <v-radio value="simple" :label="t('sign.simple')" />
            <v-radio value="avanzada" :label="t('sign.advanced')" />
          </v-radio-group>
          <v-alert v-if="advanced" type="info" variant="tonal" density="compact" class="mt-2 text-body-2" :text="t('sign.advanced_note')" />
          <p v-else class="text-caption mt-1">{{ t('sign.simple_note') }}</p>
          <v-divider class="my-3" />

          <template v-if="placing && !advanced">
            <p class="text-subtitle-2 mb-2">{{ t('sign.signers') }}</p>
            <div class="d-flex">
              <v-select v-model="chosen" :items="people" item-title="name" item-value="id" :label="t('sign.add_signer')" hide-details class="mr-2" data-test="signer-select" />
              <v-btn height="48" data-test="add-signer" @click="addSigner">{{ t('common.add') }}</v-btn>
            </div>
            <v-list density="compact">
              <v-list-item v-for="(slot, index) in slots" :key="slot.signer" :active="index === active" :title="`${index + 1}. ${slot.name}`" :subtitle="slot.page ? t('sign.placed', { page: slot.page }) : t('sign.click_to_place')" @click="active = index">
                <template #append><v-btn :icon="mdiClose" size="small" variant="text" :aria-label="t('common.remove')" @click.stop="slots.splice(index, 1)" /></template>
              </v-list-item>
            </v-list>
            <p class="text-caption mb-3">{{ t('sign.freeze_note') }}</p>
            <v-btn color="primary" variant="flat" block :loading="busy" :disabled="!slots.length || slots.some((slot) => !slot.page)" data-test="put-to-signature" @click="send">{{ t('sign.put') }}</v-btn>
          </template>

          <template v-else-if="item.state === 'en_firma'">
            <p class="text-subtitle-2 mb-2">{{ t('sign.signers') }}</p>
            <v-list density="compact">
              <v-list-item v-for="slot in item.slots" :key="slot.order" :title="`${slot.order}. ${slot.signer}`" :subtitle="slot.signed_at ? t('sign.signed_at', { at: $when(slot.signed_at) }) : t('sign.pending')" />
            </v-list>
            <template v-if="mine">
              <v-text-field v-if="needsPassword" v-model="password" type="password" :label="t('sign.confirm_password')" autocomplete="current-password" />
              <p class="text-caption mb-3">{{ t('sign.what_signing_means') }}</p>
              <v-btn color="secondary" variant="flat" block :loading="busy" data-test="sign" @click="sign">{{ t('sign.sign') }}</v-btn>
            </template>
            <p v-else class="text-body-2">{{ t('sign.not_your_turn') }}</p>
          </template>

          <template v-else-if="item.state === 'firmado'">
            <v-alert type="success" variant="tonal" density="compact" :text="t('sign.complete')" />
            <v-list density="compact">
              <v-list-item v-for="signature in item.signatures" :key="signature.orden" :title="signature.firmante?.nombre" :subtitle="`${t('sign.kind_' + signature.tipo)} · ${$when(signature.firmado_en)}`" />
            </v-list>
            <p v-if="item.final_certificate" class="text-caption">{{ t('sign.certificate', { hash: (item.final_certificate.hash_documento_firmado || item.hash).slice(0, 16) }) }}</p>
          </template>
        </v-card>
      </v-col>
    </v-row>
  </div>
</template>
