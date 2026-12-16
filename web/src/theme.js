// The look of the manager: Material Design 3 on Vuetify. One tonal palette
// (petrol blue on warm paper, plum for the act of signing),
// flat surfaces on a tinted background, round shapes. Every colour the screens
// use is named here; components and styles.css refer to them by name.
export const theme = {
  defaultTheme: 'light',
  themes: {
    light: {
      dark: false,
      colors: {
        primary: '#15506b',
        'on-primary': '#ffffff',
        'primary-container': '#cde5f0',
        'on-primary-container': '#001f2b',
        secondary: '#6d3a5d',
        'on-secondary': '#ffffff',
        'secondary-container': '#f6d9ea',
        'on-secondary-container': '#2a0f22',
        background: '#f3f1ec',
        'on-background': '#1c1b19',
        surface: '#ffffff',
        'on-surface': '#1c1b19',
        'surface-container': '#f3f1ec',
        'surface-container-high': '#e6e2d9',
        'on-surface-variant': '#4a473f',
        outline: '#7b776d',
        'outline-variant': '#ccc7bb',
        error: '#b3261e',
        success: '#146c2e',
        warning: '#9a5b00',
        info: '#15506b',
        'warning-container': '#fae6b8',
        'on-warning-container': '#4a2c00',
      },
      variables: {
        'border-color': '#4a473f',
        'border-opacity': 0.16,
        'medium-emphasis-opacity': 0.72,
      },
    },
  },
}

const field = { variant: 'outlined', density: 'comfortable', rounded: 'lg', color: 'primary' }

export const defaults = {
  VAppBar: { flat: true },
  VBtn: { variant: 'tonal', rounded: 'pill' },
  VCard: { flat: true },
  VTextField: field,
  VSelect: field,
  VTextarea: field,
  VCombobox: field,
  VFileInput: field,
  VCheckbox: { color: 'primary' },
  VRadio: { color: 'primary' },
  VSwitch: { color: 'primary', inset: true },
  VTable: { hover: true },
  VTabs: { color: 'primary' },
  VTab: { variant: 'text', rounded: 0 },
  VSnackbar: { rounded: 'lg' },
}
