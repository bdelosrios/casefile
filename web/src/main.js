import { createApp } from 'vue'
import 'vuetify/styles'
import './styles.css'
import { createVuetify } from 'vuetify'
import { aliases, mdi } from 'vuetify/iconsets/mdi-svg'
import { en, es } from 'vuetify/locale'
import App from './App.vue'
import { router } from './router'
import { t, when, language } from './i18n'
import { theme, defaults } from './theme'

const vuetify = createVuetify({
  icons: { defaultSet: 'mdi', aliases, sets: { mdi } },
  locale: { locale: language, fallback: 'en', messages: { en, es } },
  theme,
  defaults,
})

const app = createApp(App)
app.config.globalProperties.$t = t
app.config.globalProperties.$when = when
app.use(vuetify).use(router).mount('#app')
