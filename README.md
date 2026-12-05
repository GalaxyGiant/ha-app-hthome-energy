# HT Home Energy — Home Assistant Add-on Repository

HT Home (`www2.hthomeservice.com`) 에너지 사용량(난방·전기·수도·온수·가스)을 **영속 캐시 + 이번 달 증분 동기화 + MQTT Discovery + Ingress 웹 관리 UI**로 제공하는 Home Assistant Add-on 저장소입니다.

## 설치 방법
1. Home Assistant **설정 → 애드온 → 애드온 스토어 → 우측 상단 `...` → 저장소**에 이 GitHub 저장소 URL을 추가합니다.
2. **HT Home Energy** 애드온을 설치합니다.
3. **구성(Configuration)** 탭에 HT Home 로그인 정보(`username`, `password`, `site_id`, `dong`, `ho`)를 입력하고 저장한 뒤 시작합니다. (MQTT는 Mosquitto 애드온과 자동 연결됩니다.)
4. 기존 `hthome_energy` 커스텀 통합구성요소를 사용 중이었다면 엔티티 ID 충돌 방지를 위해 기존 통합구성요소를 먼저 제거한 뒤 애드온을 시작하세요.
