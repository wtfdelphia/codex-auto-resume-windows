# 기여자

> 🌐 한국어 문서입니다. English version: [`main` 브랜치의 docs/CONTRIBUTORS.md](https://github.com/songyb111-gachon/codex-auto-resume-windows/blob/main/docs/CONTRIBUTORS.md)

이 프로젝트는 한 명의 인간 관리자가 두 개의 AI 개발 도구와 함께 만들었습니다. 아래 구분은 정직하게
기록한 것입니다. AI의 기여는 상당했고, 그 사실을 숨기지 않습니다.

## songyb111-gachon

프로젝트 창시자이자 관리자. 저작권자.

- 프로젝트 착상 및 목표 정의
- 요구사항 정의
- 안전 제약 정의 (로컬 전용, 읽기 전용, exact-thread, fail-closed, 그리고 사용 금지 기법 목록)
- 아키텍처 방향 결정
- 실제 Windows / ChatGPT / Codex 환경 제공 및 검증
- 테스트 및 검증 의사결정
- 최종 승인
- 배포 및 유지관리

## OpenAI Codex

*AI 지원 개발 기여.*

- Windows ChatGPT/Codex 데스크톱 앱 아키텍처 초기 조사
- Codex 프로토콜 및 로컬 상태 조사
- exact-thread queue 개념 증명
- loaded / notLoaded 동작 검증. 이 프로젝트의 핵심 제한을 규명한 실측을 포함합니다.
- `usageLimitExceeded` 및 재설정 시각 조사
- 감지기, 영속 저장소, Windows 어댑터, 최초 스케줄러의 초기 구현

## Anthropic Claude Code

*AI 지원 개발 기여.*

- Codex 프로토타입 인수 및 검토
- 워처 루프, CLI, Windows 통합, 영속성 완성
- 자동 테스트 확장
- 정확성 버그 수정. 인수받은 프로토타입을 종단간 동작 불능으로 만들던 버그 두 건 포함.
- 보안 검토 및 적대적 감사 (3회, 그리고 뮤테이션 테스트, crash-window 매트릭스, 교차 프로세스 경쟁 시험)
- 공개 배포 준비
- v0.6.x의 개발, 유지보수, 릴리스: 대시보드, 두 판, 설치 프로그램과 릴리스 자체. 릴리스마다의 내용은
  [CHANGELOG.md](CHANGELOG.md)에 있습니다

## 문제를 알리고, 제안하고, 시험해 주신 분들

아래는 모두 프로젝트 밖에서 도와 주신 분들이며, 처음 도와 주신 순서입니다.

- [@cervinho](https://github.com/cervinho) 님은 모든 복구가 끝나면 컴퓨터를 종료하거나 절전 상태로 두는 기능을
  요청했고([토론 #22](https://github.com/songyb111-gachon/codex-auto-resume-windows/discussions/22)), 뒤에는 직접 고른 작업이 끝나면 같은 동작을 하는
  기능을 요청해 고급판에 들어갔습니다([토론 #57](https://github.com/songyb111-gachon/codex-auto-resume-windows/discussions/57)). 이어서
  앱이 알림을 띄울 때 백신이 PowerShell을 막는 것을 찾아 주어, 앱이 PowerShell에 인코딩된 명령줄을 더는 넘기지 않게
  되었습니다([#65](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/65)). 뒤에 v0.6.25에서 고친 것을
  전원 동작까지 처음부터 끝까지 써 보며 다시 확인해 주셨습니다.
- [@barkshah2002-pixel](https://github.com/barkshah2002-pixel) 님은 감지되지 않은 사용량 한도 중단을
  알렸고([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27)), 워처가 이어 가지 않은 실패한 턴을 이유와 함께 기록하자고 제안했습니다.
- [@ZionZhang42](https://github.com/ZionZhang42) 님은 그 감지 누락의 원인을 증명했습니다([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27)).
- [@aca22jy](https://github.com/aca22jy) 님은 Codex가 턴을 다른 ID로 기록하는 대화를 알렸고, 그에 앞서 데스크톱 대화에서 감지가 빠진 경우도 알렸습니다([#27](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/27), [#30](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/30)).
- [@Hunweibyn](https://github.com/Hunweibyn) 님은 사용량 한도를 미리 지켜보고 안전하게 멈췄다가 다시
  시작하자고 제안했습니다([#29](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/29)).
- [@TheEleage](https://github.com/TheEleage) 님은 자신의 포크에서 러시아어 문구를 검토해 주셨고, 러시아어 *지금 다시 확인* 버튼과
  그 버튼을 인용하는 두 문구는 그 표현을 따릅니다.
- [@Zephreo](https://github.com/Zephreo) 님은 실행 중이던 목표를 이어서 하자고 제안했습니다([#36](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/36)).
- [@Kdevaulo](https://github.com/Kdevaulo) 님은 Codex Desktop에서 이어 간 터미널 대화가 복구에서 빠지는 문제([#37](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/37))와
  GitHub에 닿지 못할 때 잘못 알려 주는 업데이트 상태([#41](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/41))를 알렸고,
  사용량 한도가 풀린 뒤 목표를 다시 이어 가게 하는 수정([#49](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/49))과, Codex의 관리되는 데몬이 도는 곳에서 이어서 하기를 그 데몬으로 보내고
  영수증 없는 대기열 응답이 무엇이었는지 정해진 말로 남기는 수정([#53](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/53))을 보내 주셨습니다. 목표 이어서 하기가 한 대화의
  상한에 닿은 뒤 사용량 한도가 풀려도 목표가 멈춘 채 남는 문제도 알려 주셨고, 워처가 확인한 초기화는 그 상한에 세지 않는 수정을 제안해
  주셨습니다([#59](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/59)). 이어서 bin 폴더가 없을 때 설치 프로그램이 Microsoft Store판 Codex 엔진을 찾게 하는
  수정([#69](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/69))을 보내 주셨고, Codex 엔진이 업데이트되어도 기본 목표 이어서 하기가 계속 되게 하자는 제안과 함께
  측정·호환성 코드를 검토해 주셔서, 새 엔진에서 M2b를 다시 측정하게 되었습니다([#70](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/70)). 진행 중인 기본 목표가
  사용량 한도 초기화를 여러 번 거치면 연쇄 상한에서 멈춘다는 것도 알려 주셨습니다([#73](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/73)).
- [@weng-wen-jun](https://github.com/weng-wen-jun) 님은 오래된 대기 중 복구를 정리하는 수동 '다시 살펴보고 정리'를
  요청했고([#39](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/39)), 이어서 대기열 메시지를 위한 대기 중과 편집 창, 그리고 지금 다시 확인과 다시 살펴보기의
  사용량 확인, 그리고 대화 찾기가 된 검색할 수 있는 대화 선택을 제안했고, 이어서 대기열 메시지의 말 옆에 그림, 직접 조종(steer) 보내기 방식,
  기록의 끝까지 따라가기 보기가 된 후속 제안을 했습니다([#50](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/50)). 또 앱 서버
  짝짓기 수정이 더 새 Codex 앱에서도 처음부터 끝까지 듣는 것을 확인해 주셨고, 옛 판 사용자를 먼저 업데이트로 안내하도록 사용 안내서를
  고치게 한 의견을 주셨습니다([#67](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/67)).
- [@kano0222](https://github.com/kano0222) 님은 에이전트가 만든 대화를 사람이 입력창에서 이어 써도 복구하지 않는 문제를 알리고,
  그 원인을 코드의 정확한 규칙까지 짚어 주셨습니다([#54](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/54)).
- [@CuuuuteBrainGoo](https://github.com/CuuuuteBrainGoo) 님은 알림 영역에서 대시보드를 열 때마다 창이 하나 더 열리는 문제를
  알려 주셨습니다([#55](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/55)).
- [@Chen017](https://github.com/Chen017) 님은 Codex 앱이 엔진을 늘 쓰던 폴더가 아니라 자기 패키지에서 실행하는 PC에서 모든 복구가 기다리기만 한다는
  것을, 엔진 경로를 코드에서 읽어 정확히 짚고 진단 정보를 붙여 알려 주셨습니다([#58](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/58)).
- [@Amin-Tgz](https://github.com/Amin-Tgz) 님은 페르시아어를 보내 주셨습니다. 두 판의 카탈로그, 모든 화면에서 오른쪽에서 왼쪽으로 쓰는 언어로서의
  페르시아어, 그리고 문서의 언어 목록과 개수입니다([#63](https://github.com/songyb111-gachon/codex-auto-resume-windows/pull/63)).
- [@7Magicbunny](https://github.com/7Magicbunny) 님은 `codex exec` 실행에서 Codex Desktop으로 갈라 온 대화가 복구에서 빠지는 문제를, 그 기록의 모양과 직접 확인한
  수정과 함께 알려 주셨습니다([#66](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/66)).
- [@a115599663322](https://github.com/a115599663322) 님은 Codex 앱이 서버를 앱 자신의 도우미 프로세스 아래에서 시작하면 모든 복구가 기다리기만 한다는 것을,
  원인을 코드에서 읽어 내고 패치와 함께 알려 주셨습니다([#67](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/67)).
- [@harshespop](https://github.com/harshespop) 님은 그 수정 전 버전에서 사용량 한도 재설정 때 같은 기다림이 생긴다는 것을, 프로세스 트리와 워처의 시간순 기록, 코드에서 읽어 낸 규칙과
  함께 알려 주셨습니다([#68](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/68)).
- [@godadom](https://github.com/godadom) 님은 워처가 대화를 복구한 뒤에는 5시간 창 일찍 시작이 멈춘다는 것을, 데이터베이스가 자기 잠금을 기다리는
  원인까지 짚어 알려 주셨습니다([#72](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/72)).
- [@umeyir061](https://github.com/umeyir061) 님은 저장한 Codex 계정 두 개가 저장한 계정 목록에서 같은 줄인 이메일 주소로 보여
  어느 줄이 어느 계정인지 알 수 없다는 것을 화면과 함께 알려 주셨고, 이어서 주소 전체를 보여 주는 스위치를 *Codex 계정 바꾸기*에도 두자고
  청해 주셨습니다([#74](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/74)).
- [@wwwcome2026](https://github.com/wwwcome2026) 님은 Windows가 다른 드라이브로 옮긴 Codex 앱을 워처가 전혀 알아보지 못한다는 것을, 원인이 된
  경로 검사를 정확히 짚고 수정 방법까지 제안하며 알려 주셨습니다([#75](https://github.com/songyb111-gachon/codex-auto-resume-windows/issues/75)).

## AI 기여자에 대한 참고

**OpenAI Codex와 Anthropic Claude Code는 AI 개발 도구이지 인간 기여자나 GitHub 계정이 아닙니다.**

의미 있는 설계와 구현 작업을 수행했고, 소스를 읽는 사람이 이 코드가 어떻게 만들어졌는지 알 권리가 있기
때문에 여기에 기록합니다. 다만 의도적으로 다음은 하지 **않았습니다**.

- GitHub 계정, 프로필, 기여자 아바타 부여
- 저작권자로 명시
- 지어낸 이메일 주소 부여

Claude와 함께 쓴 커밋에는 그것을 쓴 Claude 모델의 이름을 밝히는 `Co-Authored-By` 트레일러가 붙어 있으며,
주소는 Anthropic 자신의 `noreply@anthropic.com`입니다. 사람은, 곧 관리자와 무언가를 신고하거나 제안한 모든 사람은
GitHub 로그인으로 기록합니다.

저작권은 인간 관리자에게 있습니다. 안전 속성을 포함한 이 코드에 대한 책임은 도구가 아니라 관리자에게
있습니다.

단계별 개발 과정은 [docs/DEVELOPMENT.md](DEVELOPMENT.md)를 참고하세요.
