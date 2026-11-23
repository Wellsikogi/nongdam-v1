import {
  NOTIFICATION_SETTING_ITEMS,
  setNotificationSetting,
  useNotificationSettings,
} from '../../lib/notificationSettings';
import { cn } from '../../lib/cn';
import { useAuth } from '../../context/AuthContext';
import Switch from '../../components/ui/Switch';
import TabPanel from './TabPanel';

/**
 * 마이페이지 '알림 설정' — 헤더 알림 드롭다운에 어떤 알림을 띄울지 고른다.
 * 여기서 끈 종류는 헤더 종 아이콘의 목록과 읽지 않음 개수에서 즉시 빠진다
 * (lib/notificationSettings.ts 의 스토어를 NotificationBell 이 같이 구독한다).
 */
export default function NotificationSettingsTab() {
  const settings = useNotificationSettings();
  const { user } = useAuth();
  const items = NOTIFICATION_SETTING_ITEMS.filter(
    (item) => !item.adminOnly || user?.role === 'ADMIN',
  );
  const onCount = items.filter((item) => settings[item.kind]).length;

  return (
    <TabPanel title="알림 설정" desc="각종 알림의 on/off를 설정할 수 있습니다.">
      <div className="rounded-xl border border-line bg-surface shadow-card">
        <div className="flex items-center justify-between gap-3 px-[18px] py-3 text-[12.5px] text-ink-3">
          <span>켜둔 알림</span>
          <span className="tnum font-semibold">
            {onCount} / {items.length}
          </span>
        </div>

        <ul className="divide-y divide-line border-t border-line">
          {items.map((item) => {
            const enabled = settings[item.kind];
            return (
              <li
                key={item.kind}
                className="flex items-center justify-between gap-4 px-[18px] py-3.5"
              >
                <div className="min-w-0">
                  <p className="text-[14.5px] font-semibold text-ink">{item.label}</p>
                  <p className="mt-1 text-[12.5px] text-ink-3">{item.desc}</p>
                </div>

                <div className="flex shrink-0 items-center gap-2.5">
                  {/* 색만으로 상태를 구분하지 않도록 켜짐/꺼짐을 글자로도 보여준다 */}
                  <span
                    className={cn(
                      'w-8 text-right text-[12.5px] font-semibold',
                      enabled ? 'text-brand' : 'text-ink-3',
                    )}
                  >
                    {enabled ? '켜짐' : '꺼짐'}
                  </span>
                  <Switch
                    checked={enabled}
                    label={item.label}
                    onChange={(next) => setNotificationSetting(item.kind, next)}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      </div>

      {/* 실제 동작에 맞춘 문구다 — 서버는 꺼둔 종류의 알림도 쌓아두고 조회할 때
          걸러낸다. "쌓이지 않는다"고 적으면 다시 켰을 때 지난 알림이 나타나는 게
          버그처럼 보인다. */}
      <p className="mt-3 text-[12.5px] text-ink-3">
        끈 알림은 상단 알림함에 보이지 않습니다. 다시 켜면 그동안의 알림도 함께 보여요.
      </p>
    </TabPanel>
  );
}
