/** HTTP status stays available without exposing server exception bodies. */
export class HttpError extends Error {
  readonly status: number
  readonly code?: string

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.name = 'HttpError'
    this.code = code
  }
  static async fromResponse(response: Response, message: string) {
    const body: unknown = await response.json().catch(() => null)
    const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : null
    const code = detail && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string' ? detail.code : undefined
    const safeCode = [
      'REVIEW_REVISION_CONFLICT', 'REVIEW_REVISION_REQUIRED', 'REVIEW_REVISION_INVALID',
      // 보완 요청(B1)의 업무 상태 코드. 담당자 화면이 이유별 안내를 고른다.
      'SUPPLEMENT_NOT_ALLOWED', 'SUPPLEMENT_AFTER_DECISION', 'SUPPLEMENT_ALREADY_OPEN',
    ].includes(code ?? '') ? code : undefined
    return new HttpError(response.status, message, safeCode)
  }
}
