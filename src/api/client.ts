export type ApiRequest = Record<string, unknown>

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export type ApiClient = {
  post<T>(path: string, body: ApiRequest, token: string): Promise<T>
}

export function createApiClient(fetcher: typeof fetch = fetch): ApiClient {
  return {
    async post<T>(path: string, body: ApiRequest, token: string) {
      const response = await fetcher(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify(body),
      })
      const payload: unknown = await response.json()
      if (!response.ok) {
        const message = typeof payload === 'object' && payload !== null && 'error' in payload && typeof payload.error === 'string'
          ? payload.error
          : `请求失败（HTTP ${response.status}）`
        throw new ApiError(response.status, message)
      }
      return payload as T
    },
  }
}
