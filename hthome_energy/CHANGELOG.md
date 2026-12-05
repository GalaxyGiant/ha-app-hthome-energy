# Changelog

## 1.0.0
- 최초 릴리즈: HT Home Energy 통합구성요소(`hthome_energy`)를 독립 HA Add-on으로 전환
- `/data/cache.json` 영속 캐시 도입 (HA/애드온 재부팅 시 외부 API 호출 0회, 딜레이 0초)
- 이번 달 증분 동기화 지원 (전년도·과거 월 데이터 재조회 방지, 요청 간 딜레이+지터로 차단 예방)
- MQTT Discovery로 기존 `sensor.hthome_energy_<type>` / `_monthly` (`history`, `history_bf`, `last_updated_kst`) 100% 호환 제공
- 수동 제어 버튼 7종(전체 증분, 전체 새로 가져오기, 에너지 5종 개별 갱신) 및 Ingress 웹 관리 페이지 추가
