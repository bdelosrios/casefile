<script setup>
// Whom a case file or a document concerns (D35). It must be answered.
import { mdiClose, mdiPlus } from '@mdi/js'
import { t, list } from '../i18n'

const model = defineModel({ type: Object, required: true })
const samples = list('concern.sample_people')
const relations = [
  { value: 'para', title: t('concern.for') },
  { value: 'en_representacion_de', title: t('concern.on_behalf_of') },
]
function add(person = { identificador: '', nombre: '' }) {
  model.value.personas.push({ ...person, relacion: 'para' })
}
</script>

<template>
  <fieldset class="pa-3 mb-4 rounded border">
    <legend class="text-body-2 px-1">{{ t('concern.legend') }}</legend>
    <v-checkbox v-model="model.nadie_en_particular" :label="t('concern.nobody')" density="compact" hide-details data-test="concern-nobody" />
    <template v-if="!model.nadie_en_particular">
      <v-row v-for="(person, index) in model.personas" :key="index" dense class="mt-1">
        <v-col cols="12" sm="3"><v-select v-model="person.relacion" :items="relations" :label="t('concern.relation')" hide-details /></v-col>
        <v-col cols="12" sm="4"><v-text-field v-model="person.identificador" :label="t('concern.identifier')" hide-details /></v-col>
        <v-col cols="10" sm="4"><v-text-field v-model="person.nombre" :label="t('concern.name')" hide-details /></v-col>
        <v-col cols="2" sm="1"><v-btn :icon="mdiClose" variant="text" :aria-label="t('common.remove')" @click="model.personas.splice(index, 1)" /></v-col>
      </v-row>
      <div class="mt-2">
        <v-btn size="small" :prepend-icon="mdiPlus" class="mr-2" @click="add()">{{ t('concern.add') }}</v-btn>
        <v-btn v-for="person in samples" :key="person.identificador" size="small" variant="text" :data-test="`concern-${person.identificador}`" @click="add(person)">{{ person.nombre }}</v-btn>
      </div>
    </template>
  </fieldset>
</template>
