import axios from 'axios'

const TOKEN_KEY = 'admin_token'
const REFRESH_KEY = 'admin_refresh'
const INFO_KEY = 'admin_info'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000
})

// 不带拦截器的裸实例：用于刷新令牌，避免递归拦截
const raw = axios.create({ baseURL: '/api', timeout: 30000 })

/** 登录/换校/刷新成功后统一落盘 */
export function persistLogin(data) {
  if (data?.access_token) localStorage.setItem(TOKEN_KEY, data.access_token)
  if (data?.refresh_token) localStorage.setItem(REFRESH_KEY, data.refresh_token)
  if (data?.admin) localStorage.setItem(INFO_KEY, JSON.stringify(data.admin))
}

export function clearLogin() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_KEY)
  localStorage.removeItem(INFO_KEY)
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

// 同一时刻只发一次刷新请求，其余请求排队等结果
let refreshingPromise = null

function refreshAccessToken() {
  const rt = localStorage.getItem(REFRESH_KEY)
  if (!rt) return Promise.reject(new Error('no refresh token'))
  if (!refreshingPromise) {
    refreshingPromise = raw
      .post('/auth/refresh', { refresh_token: rt })
      .then(res => {
        persistLogin(res.data)
        return res.data.access_token
      })
      .finally(() => { refreshingPromise = null })
  }
  return refreshingPromise
}

function redirectToLogin() {
  if (window.location.pathname.startsWith('/admin') && !window.location.pathname.includes('/admin/login')) {
    window.location.href = '/admin/login'
  }
}

api.interceptors.request.use(config => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  res => res,
  async err => {
    const cfg = err.config || {}
    const url = cfg.url || ''
    const isAuthPath = url.includes('/auth/login') || url.includes('/auth/refresh')

    // access token 过期：静默换新后重放原请求，用户无感
    if (err.response?.status === 401 && !isAuthPath && !cfg.__retried) {
      try {
        const token = await refreshAccessToken()
        cfg.__retried = true
        cfg.headers = cfg.headers || {}
        cfg.headers.Authorization = `Bearer ${token}`
        return api(cfg)
      } catch (e) {
        // 刷新也失败（超过 30 天没用过 / 账号被删），走下面清登录态
      }
    }

    if (err.response?.status === 401 && !isAuthPath) {
      clearLogin()
      redirectToLogin()
    }
    return Promise.reject(err)
  }
)

export default api
