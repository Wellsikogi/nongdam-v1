import { useState } from 'react';
import { cn } from '../../lib/cn';

/**
 * 품목별 일러스트 아이콘 (/public/produce-icons/{itemId}.svg).
 * 파일명이 PriceItem.itemId 와 그대로 맞아떨어지도록 되어 있다.
 *
 * 서비스 품목 36종의 아이콘은 하나의 아이콘 시트에서 잘라낸 것이라 여백·크기가
 * 고르고(정사각 캔버스 + 동일 여백), 배경이 투명해서 밝은 카드와 딥그린 패널
 * 어디에 올려도 흰 박스가 보이지 않는다.
 *
 * 아직 아이콘이 없는 품목이 추가되면 이미지 로드 실패 시 조용히 숨긴다.
 */
export default function ProduceIcon({
  itemId,
  size = 40,
  className,
}: {
  itemId: string;
  size?: number;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  if (failed) return null;

  return (
    <img
      src={`/produce-icons/${itemId}.svg`}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      className={cn('shrink-0 object-contain', className)}
      style={{ width: size, height: size }}
      onError={() => setFailed(true)}
    />
  );
}
