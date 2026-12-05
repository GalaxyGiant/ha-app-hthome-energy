# HT Home Energy Add-on

HT Home (`www2.hthomeservice.com`) 에너지 사용량(난방·전기·수도·온수·가스)을 독립 프로세스로 조회하고, 영속 캐시와 MQTT Discovery를 통해 Home Assistant에 제공하는 애드온입니다.

## 주요 특징
- **재부팅 시 딜레이 0초**: `/data/cache.json`에 일간·월간·전년도 이력을 저장해 HA나 애드온이 재시작되어도 외부 서버를 다시 호출하지 않고 캐시를 즉시 MQTT로 발행합니다.
- **이번 달 증분 동기화**: 평상시 동기화는 이번 달 일간 데이터(5회 호출)만 조회하며, 전년도/연간 데이터는 캐시가 없거나 연·월이 바뀔 때만 조회해 서버 부하 및 차단 위험을 최소화합니다.
- **기존 대시보드 100% 호환**: `sensor.hthome_energy_<type>` 및 `sensor.hthome_energy_<type>_monthly`에 `history`, `history_bf`, `last_updated_kst` 속성을 기존 통합구성요소와 동일한 형식으로 발행합니다.
- **Ingress 웹 UI + MQTT 버튼**: 애드온 웹 UI 또는 HA 버튼 엔티티(`button.hthome_energy_*`)로 전체 증분 동기화, 전년도 포함 전체 재조회, 에너지별 개별 갱신을 실행할 수 있습니다.
