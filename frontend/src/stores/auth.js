import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '@/api'

export const useAuthStore = defineStore('auth', () => {
  const initialized = ref(false)
  const loading = ref(false)
  const authEnabled = ref(false)
  const authenticated = ref(false)
  const username = ref('')

  function applyState(payload = {}) {
    authEnabled.value = Boolean(payload.auth_enabled)
    authenticated.value = Boolean(payload.authenticated)
    username.value = payload.username || ''
    initialized.value = true
  }

  async function initialize(force = false) {
    if (initialized.value && !force) {
      return
    }
    loading.value = true
    try {
      const payload = await authApi.me()
      applyState(payload)
    } catch (error) {
      authEnabled.value = true
      authenticated.value = false
      username.value = ''
      initialized.value = true
      throw error
    } finally {
      loading.value = false
    }
  }

  async function login(credentials) {
    loading.value = true
    try {
      const payload = await authApi.login(credentials)
      applyState(payload)
      return payload
    } finally {
      loading.value = false
    }
  }

  async function logout() {
    loading.value = true
    try {
      await authApi.logout()
      authEnabled.value = true
      authenticated.value = false
      username.value = ''
      initialized.value = true
    } finally {
      loading.value = false
    }
  }

  function markExpired() {
    authEnabled.value = true
    authenticated.value = false
    username.value = ''
    initialized.value = true
  }

  return {
    initialized,
    loading,
    authEnabled,
    authenticated,
    username,
    initialize,
    login,
    logout,
    markExpired
  }
})
