# HT Home Energy — Home Assistant Add-on Repository

<p align="center">
  <img src="hthome_energy/logo.png" alt="HT Home Energy Logo" width="160" />
</p>

> ⚠️ **비공식 통합 고지**
> 이 프로젝트는 **비공식 통합**입니다. 비공개 클라우드 프로토콜 및 웹 API 구조는 서비스 제공사의 사정에 따라 예고 없이 변경될 수 있습니다.

> 💡 **서버 부하 주의 및 권장 조회 주기**
> 해당 클라우드 서비스 서버에 부하를 주지 않도록 주의해 주시기 바라며, 자동 조회 주기는 **12시간 간격(`720`분) 이상을 권장**합니다.

---

## 개요 및 개발 취지

HT Home (`www2.hthomeservice.com`) 에너지 사용량(난방·전기·수도·온수·가스)을 **1회 조회 후 애드온 내부(`/data/cache.json`)에 영구 저장·누적 관리**하고, Home Assistant에 **MQTT Discovery + Ingress 웹 관리 UI**로 제공하는 독립 실행형 애드온입니다.

- **영구 기록 관리**: 이미 확정된 과거 연도·월간·일간 데이터를 애드온에 저장해 두고 재조회하지 않으므로, HA/애드온 재시작 시에도 외부 서버 호출 없이 즉시 데이터를 제공합니다.
- **서버 부하 최소화**: 평상시 자동 동기화는 이번 달 변동분만 최소한으로 갱신하며, 동기화 완료 즉시 외부 서버와의 HTTP 연결을 완전히 종료합니다.
- **다년간 아카이브 조회**: Ingress 웹 UI에서 난방·수도·가스·온수·전기 탭별로 연도별(월간) 및 일간 누적 기록을 조회하고 관리할 수 있습니다.

## 설치 방법

1. Home Assistant **설정 → 애드온 → 애드온 스토어 → 우측 상단 `⋮` → 저장소**에 아래 URL을 추가합니다.
   ```text
   https://github.com/GalaxyGiant/ha-app-hthome-energy
   ```
2. **HT Home Energy** 애드온을 설치합니다.
3. **구성(Configuration)** 탭에 HT Home 로그인 정보(`username`, `password`, `site_id`, `dong`, `ho`)와 자동 동기화 주기(권장: `720`분 = 12시간)를 입력하고 저장한 뒤 시작합니다. (MQTT는 Mosquitto 애드온과 자동 연결됩니다.)
4. 기존 `hthome_energy` 커스텀 통합구성요소를 사용 중이었다면 엔티티 ID 충돌 방지를 위해 기존 통합구성요소를 먼저 제거한 뒤 애드온을 시작하세요.
