<script setup>
// The quoted passage of a legal source: the three fields the format stores.
import { t } from '../i18n'

defineProps({
  cite: { type: Object, required: true },
  sources: { type: Array, required: true },
  base: { type: String, required: true },      // place of the item, as the server names it
  problems: { type: Function, required: true },
  optional: { type: Boolean, default: false },
})
defineEmits(['read'])
const field = (base, name) => `${base}/cita/${name}`.replaceAll('/', '-')
</script>

<template>
  <div class="quote-box mt-2 pa-3">
    <div class="d-flex align-center mb-2">
      <span class="text-caption text-medium-emphasis">{{ optional ? t('editor.cite_optional') : t('editor.cite') }}</span>
      <v-spacer />
      <v-btn v-if="cite.fuente" size="x-small" variant="text" @click="$emit('read', cite.fuente)">{{ t('editor.read_source') }}</v-btn>
    </div>
    <v-row dense>
      <v-col cols="12" md="8">
        <v-select v-model="cite.fuente" :items="sources" item-title="titulo" item-value="id" :label="t('editor.cite_source')" :clearable="optional" density="compact" :error-messages="problems(`${base}/cita/fuente`)" :data-test="field(base, 'fuente')" />
      </v-col>
      <v-col cols="12" md="4">
        <v-text-field v-model="cite.articulo" :label="t('editor.cite_article')" density="compact" :name="field(base, 'articulo')" :error-messages="problems(`${base}/cita/articulo`)" />
      </v-col>
      <v-col cols="12">
        <v-textarea v-model="cite.texto" :label="t('editor.cite_text')" :hint="t('editor.cite_text_hint')" persistent-hint rows="2" auto-grow density="compact" :name="field(base, 'texto')" :error-messages="problems(`${base}/cita/texto`)" />
      </v-col>
    </v-row>
  </div>
</template>
