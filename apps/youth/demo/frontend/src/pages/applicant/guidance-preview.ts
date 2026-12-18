/** 첫 문단이 길어도 신청 버튼 옆에는 짧은 소개만 표시한다. */
export function guidancePreview(text: string) {
  const full = text.trim()
  const first = full.split(/\r?\n/, 1)[0].trim()
  const chars = Array.from(first)
  return {
    summary: chars.length > 160 ? chars.slice(0, 160).join('').trimEnd() + '…' : first,
    expandable: first !== full || chars.length > 160,
  }
}
