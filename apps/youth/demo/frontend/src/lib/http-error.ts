import { parseRetryAfter } from './retry-after.ts'
/** HTTP status stays available without exposing server exception bodies. */
export class HttpError extends Error {
  readonly status: number
  readonly code?: string
  readonly retryAfterSeconds: number | null

  constructor(status: number, message: string, code?: string, retryAfterSeconds: number | null = null) {
    super(message)
    this.status = status
    this.name = 'HttpError'
    this.code = code
    this.retryAfterSeconds = retryAfterSeconds
  }
  static async fromResponse(response: Response, message: string) {
    const body: unknown = await response.json().catch(() => null)
    const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : null
    const code = detail && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string' ? detail.code : undefined
    const safeCode = ['REVIEW_REVISION_CONFLICT', 'REVIEW_REVISION_REQUIRED', 'REVIEW_REVISION_INVALID',
      'SUPPLEMENT_ALREADY_OPEN', 'SUPPLEMENT_AFTER_DECISION', 'SUPPLEMENT_NOT_ALLOWED'].includes(code ?? '') ? code : undefined
    return new HttpError(response.status, message, safeCode, parseRetryAfter(response.headers.get('Retry-After')))
  }
}
