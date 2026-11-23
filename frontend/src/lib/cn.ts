type ClassValue = string | number | null | undefined | false;

/** 조건부 className 을 합친다. (clsx 의 최소 구현) */
export function cn(...classes: ClassValue[]): string {
  return classes.filter(Boolean).join(' ');
}
