<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { load, fail } from '../session'
import { mdiChevronRight } from '@mdi/js'
import { t, list } from '../i18n'

const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const busy = ref(false)
const users = list('login.sample_users')

async function enter() {
  busy.value = true
  try {
    await api.post('/api/login', { username: username.value, password: password.value })
    await load()
    router.push(route.query.next || '/')
  } catch (error) {
    fail(error)
  } finally {
    busy.value = false
  }
}
const initials = (name) => name.split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toUpperCase()
function pick(user) {
  username.value = user.username
  password.value = t('login.sample_password')
}
</script>

<template>
  <v-row justify="center" class="mt-2">
    <v-col cols="12" sm="9" md="6" lg="5">
      <v-card class="pa-8" rounded="xl">
        <h1 class="text-h5 mb-6">{{ t('login.title') }}</h1>
        <v-form @submit.prevent="enter">
          <v-text-field v-model="username" :label="t('login.username')" name="username" autocomplete="username" autofocus />
          <v-text-field v-model="password" :label="t('login.password')" name="password" type="password" autocomplete="current-password" />
          <v-btn type="submit" color="primary" variant="flat" size="large" block :loading="busy" data-test="enter">{{ t('login.enter') }}</v-btn>
        </v-form>
        <v-btn block disabled variant="outlined" size="large" class="mt-3">{{ t('login.claveunica') }}</v-btn>
        <p class="text-caption mt-2 text-center">{{ t('login.claveunica_note') }}</p>
        <v-divider class="my-5" />
        <p class="text-body-2 text-medium-emphasis mb-2">{{ t('login.sample_intro') }}</p>
        <v-list lines="two" class="pa-0">
          <v-list-item v-for="user in users" :key="user.username" :title="user.name" :subtitle="user.role" :active="username === user.username" :data-test="`sample-${user.username}`" @click="pick(user)">
            <template #prepend><span class="avatar mr-4" aria-hidden="true">{{ initials(user.name) }}</span></template>
            <template #append><v-icon :icon="mdiChevronRight" size="20" class="text-medium-emphasis" /></template>
          </v-list-item>
        </v-list>
      </v-card>
    </v-col>
  </v-row>
</template>
