<script setup>
// The guided tour (prototype D28): what a reviewer can do in ten minutes, in
// order, and what is real, simulated or not connected at each step.
import { ref } from 'vue'
import { mdiClose } from '@mdi/js'
import { session } from '../session'
import { t, list } from '../i18n'

defineEmits(['close'])
const steps = list('tour.steps')
const open = ref([Number(localStorage.getItem('tour-step') || 0)])
function remember(value) {
  if (value.length) localStorage.setItem('tour-step', String(value[value.length - 1]))
}
function link(step) {
  if (step.link === 'node') return session.links.node
  if (step.link === 'second') return session.links.second
  return null
}
</script>

<template>
  <div class="panel">
    <div class="panel-surface tour">
      <div class="d-flex align-center mb-1">
        <h2 class="text-subtitle-1">{{ t('tour.title') }}</h2>
        <v-spacer />
        <v-btn :icon="mdiClose" size="small" variant="text" :aria-label="t('common.close')" @click="$emit('close')" />
      </div>
      <p class="text-body-2 text-medium-emphasis mb-3">{{ t('tour.intro') }}</p>
      <v-expansion-panels v-model="open" multiple flat variant="accordion" @update:model-value="remember">
        <v-expansion-panel v-for="(step, index) in steps" :key="index" :value="index" :data-test="`tour-step-${index + 1}`">
          <v-expansion-panel-title><span class="step-number">{{ index + 1 }}</span>{{ step.title }}</v-expansion-panel-title>
          <v-expansion-panel-text>
            <p class="text-body-2">{{ step.text }}</p>
            <p v-if="step.as" class="text-body-2 mt-2"><strong>{{ t('tour.as') }}</strong> {{ step.as }}</p>
            <p v-if="step.note" class="text-caption mt-2">{{ step.note }}</p>
            <v-btn v-if="step.to" size="small" color="primary" class="mt-3" :to="step.to">{{ step.go || t('tour.go') }}</v-btn>
            <v-btn v-if="link(step)" size="small" color="primary" class="mt-3" :href="link(step)" target="_blank" rel="noopener">{{ step.go || t('tour.go') }}</v-btn>
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>
      <p class="text-caption mt-3">{{ t('tour.password', { password: t('login.sample_password') }) }}</p>
    </div>
  </div>
</template>
