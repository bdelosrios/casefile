<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDisplay } from 'vuetify'
import { mdiFolderOutline, mdiFolderOpenOutline, mdiFileTreeOutline, mdiRobotOutline, mdiAccountMultipleOutline, mdiOfficeBuildingOutline, mdiHistory, mdiLogout, mdiMapMarkerPath, mdiInformationOutline, mdiTranslate, mdiCheck } from '@mdi/js'
import { session, notice, logout, expired } from './session'
import { t, language, setLanguage, LANGUAGES } from './i18n'
import Tour from './components/Tour.vue'

const route = useRoute()
const router = useRouter()
const { mdAndDown, smAndDown } = useDisplay()
const tour = ref(localStorage.getItem('tour') !== 'closed')
const moving = ref(false)
const user = computed(() => session.user)
const official = computed(() => user.value && user.value.role === 'official')
// Where a person can go, by role. The rail on wide screens and the bottom bar
// on narrow ones show the same places.
const places = computed(() => {
  if (!user.value) return []
  return official.value
    ? [{ to: '/expedientes', icon: mdiFolderOutline, label: t('nav.case_files') },
       { to: '/procedimientos', icon: mdiFileTreeOutline, label: t('nav.procedures') },
       { to: '/asistente', icon: mdiRobotOutline, label: t('nav.connector') }]
    : [{ to: '/administracion/usuarios', icon: mdiAccountMultipleOutline, label: t('nav.admin_users') },
       { to: '/administracion/procedimientos', icon: mdiFileTreeOutline, label: t('nav.admin_procedures') },
       { to: '/administracion/unidades', icon: mdiOfficeBuildingOutline, label: t('nav.admin_units') },
       { to: '/administracion/asistentes', icon: mdiRobotOutline, label: t('nav.admin_connector') },
       { to: '/administracion/bitacora', icon: mdiHistory, label: t('nav.admin_log') }]
})
const here = (place) => route.path === place.to || route.path.startsWith(place.to + '/')
const initials = computed(() => (user.value ? user.value.name.split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toUpperCase() : ''))

document.title = t('app.title')

function toggleTour() {
  moving.value = true
  setTimeout(() => { moving.value = false }, 400)
  tour.value = !tour.value
  localStorage.setItem('tour', tour.value ? 'open' : 'closed')
}
async function leave() {
  await logout()
  router.push({ name: 'login' })
}
window.addEventListener('session-ended', () => {
  if (expired()) {
    router.push({ name: 'login', query: { next: router.currentRoute.value.fullPath } })
  }
})
</script>

<template>
  <v-app :class="{ 'tour-moving': moving }">
    <v-app-bar height="68">
      <div class="brand">
        <span class="brand-mark"><v-icon :icon="mdiFolderOpenOutline" size="22" /></span>
        <div style="min-width: 0">
          <div class="brand-title">{{ t('app.title') }}</div>
          <div v-if="user" class="brand-body">{{ user.body.name }}</div>
        </div>
      </div>
      <v-spacer />
      <v-menu location="bottom end">
        <template #activator="{ props: menu }">
          <v-btn v-if="smAndDown" v-bind="menu" variant="text" :icon="mdiTranslate" :title="t('language.label')" :aria-label="t('language.label')" data-test="language" />
          <v-btn v-else v-bind="menu" variant="text" :prepend-icon="mdiTranslate" :aria-label="t('language.label')" data-test="language">{{ t('language.' + language) }}</v-btn>
        </template>
        <v-list density="compact" min-width="180">
          <v-list-item v-for="code in LANGUAGES" :key="code" :lang="code" :title="t('language.' + code)" :active="code === language" :data-test="`language-${code}`" @click="setLanguage(code)">
            <template #append><v-icon v-if="code === language" :icon="mdiCheck" size="18" /></template>
          </v-list-item>
        </v-list>
      </v-menu>
      <v-btn v-if="smAndDown" :variant="tour ? 'tonal' : 'text'" :color="tour ? 'primary' : undefined" :icon="mdiMapMarkerPath" :title="t('nav.tour')" :aria-label="t('nav.tour')" data-test="tour-toggle" @click="toggleTour" />
      <v-btn v-else :variant="tour ? 'tonal' : 'text'" :color="tour ? 'primary' : undefined" :prepend-icon="mdiMapMarkerPath" data-test="tour-toggle" @click="toggleTour">{{ t('nav.tour') }}</v-btn>
      <template v-if="user">
        <div class="user-chip" :class="{ bare: smAndDown }">
          <span class="avatar" aria-hidden="true">{{ initials }}</span>
          <span v-if="!smAndDown" data-test="user-name">{{ user.name }}</span>
          <span v-else class="d-sr-only" data-test="user-name">{{ user.name }}</span>
        </div>
        <v-btn variant="text" class="mr-2" :icon="mdiLogout" :title="t('nav.logout')" :aria-label="t('nav.logout')" @click="leave" />
      </template>
    </v-app-bar>

    <v-navigation-drawer v-if="places.length && !smAndDown" permanent floating width="96" color="background" class="rail-drawer">
      <nav class="rail">
        <router-link v-for="place in places" :key="place.to" :to="place.to" class="rail-item" :class="{ active: here(place) }" :data-test="`nav-${place.to.split('/').pop()}`" :aria-current="here(place) ? 'page' : undefined">
          <span class="rail-pill"><v-icon :icon="place.icon" size="24" /></span>
          {{ place.label }}
        </router-link>
      </nav>
    </v-navigation-drawer>

    <v-navigation-drawer v-model="tour" location="right" width="372" floating color="background" :temporary="mdAndDown">
      <Tour @close="toggleTour" />
    </v-navigation-drawer>

    <v-main>
      <div class="page" :class="{ 'wide-left': !places.length || smAndDown }">
        <div class="sample-notice" role="note"><v-icon :icon="mdiInformationOutline" size="18" />{{ t('app.sample_notice') }}</div>
        <router-view />
      </div>
    </v-main>

    <v-bottom-navigation v-if="places.length && smAndDown" grow bg-color="surface" height="64">
      <v-btn v-for="place in places" :key="place.to" :to="place.to" :active="here(place)" variant="text" rounded="0">
        <v-icon :icon="place.icon" />
        <span>{{ place.label }}</span>
      </v-btn>
    </v-bottom-navigation>

    <v-snackbar v-model="notice.show" :color="notice.color" timeout="6000" location="bottom">
      <span data-test="notice">{{ notice.text }}</span>
    </v-snackbar>
  </v-app>
</template>
