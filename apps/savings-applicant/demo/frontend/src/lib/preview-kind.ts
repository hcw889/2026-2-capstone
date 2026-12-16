export type PreviewKind = 'pdf' | 'image'

/** 파일 이름(`초본.pdf`)과 서버의 형식 값(`pdf`)을 모두 받는다. */
export function previewKind(nameOrFormat: string): PreviewKind {
  return /(^|\.)pdf$/i.test(nameOrFormat) ? 'pdf' : 'image'
}
