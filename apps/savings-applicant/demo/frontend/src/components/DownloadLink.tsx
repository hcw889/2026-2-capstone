/** 신청자가 올린 원본 파일을 내려받는 링크. 같은 출처의 자기 서류 주소(`/api/files/…`)에만 쓴다. */
import Icon from './Icon.tsx'

export default function DownloadLink({ url, name }: { url: string; name: string }) {
  return (
    <a className="btn btn--small" href={url} download={name} aria-label={`${name} 다운로드`}>
      <Icon name="fileDown" size={18} />다운로드
    </a>
  )
}
