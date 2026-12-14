# 릴리스 검증하기

> 🌐 한국어 문서입니다. English version: [`main` 브랜치의 docs/VERIFY.md](https://github.com/songyb111-gachon/codex-auto-resume-windows/blob/main/docs/VERIFY.md)

설치하려는 설치 마법사나 압축 파일이 이 프로젝트가 공개한 바로 그 파일인지 확인하는 방법, Codex 플러그인이
대신 확인해 주는 것, 릴리스를 직접 다시 빌드하는 방법, 그리고 이 모든 것이 다루지 못하는 부분을
적어 둡니다.

v0.6.11부터 릴리스는 두 판을 공개하며, 아래의 확인은 설치에 쓰는 네 파일 모두에 저마다의 이름과
`.sha256`으로 똑같이 들어맞습니다.

| 판 | 압축 파일 | 설치 마법사 |
| --- | --- | --- |
| 표준판 | `CodexAutoResume-vX.Y.Z-win-x64.zip` | `CodexAutoResume-Setup-vX.Y.Z.exe` |
| 고급판 | `CodexAutoResume-Advanced-vX.Y.Z-win-x64.zip` | `CodexAutoResume-Advanced-Setup-vX.Y.Z.exe` |

아래 명령은 표준판의 이름을 씁니다. 고급판이라면 그 자리에 고급판의 이름을 넣으세요. attestation 하나가 네
파일을 모두 담고 있으므로 `gh attestation verify`는 어느 파일을 주든 그것을 찾아내며, 설치 마법사와 압축 파일
모두에 해 볼 만합니다. 판마다 압축 파일은 `scripts/release.json`에 자기 고정값이 따로 있습니다(아래 3단계).
v0.6.10까지의 릴리스에는 표준판 압축 파일만 있습니다.

## 왜 확인해야 하는가

릴리스 압축 파일에서 풀어낸 것은(설치 마법사가 대신 풀어 주는 것도) 사용자 본인의 권한으로 실행됩니다. 따로 끄지 않는 한 로그인할
때마다 시작되어 Codex 대화에 메시지를 대기열로 넣을 수 있는 워처를 설치하고, Codex가 실행하는
플러그인을 등록합니다.

`Install.cmd`는 자신이 들어 있던 압축 파일을 확인하지 않습니다. 그것이 실행될 때는 이미 압축이 풀린
뒤이고, 설치 프로그램은 진짜 다운로드와 변조된 파일을 구별할 수 없습니다. 확인은 압축을 풀기 전에
해야 하고, 수동 경로에서는 그 확인을 직접 해야 합니다.

이 프로젝트가 빌드하는 프로그램과 스크립트에는 코드 서명이 없고, v0.6.26 이후의 압축 파일에는 서명된
파일이 하나도 없으므로(v0.6.26까지는 함께 들어 있던 Python 인터프리터에 Python Software Foundation의
서명이, Visual C++ 런타임 DLL 두 개에 Microsoft의 서명이 있었습니다. [코드 서명](#코드-서명) 참고),
보통이라면 게시자를 알려 줄 Windows 대화 상자가 이 파일들에 대해서는 알려 줄 게시자가 없습니다.
다이제스트가 곧 확인 수단입니다.

## 내려받은 설치 마법사를 실행하기 전에

`CodexAutoResume-Setup-vX.Y.Z.exe`는 릴리스 압축 파일을 파일 하나에 담은 것입니다.
`CodexAutoResume-vX.Y.Z-win-x64.zip`을 바이트 그대로 담고 있고, 임시 폴더 안에 새로 만든 자기만의 폴더에
그것을 풀어 그곳에서 그 압축 파일의 `Install.cmd`를 실행한 뒤 폴더를 지웁니다. 그러니 설치 마법사를
확인하는 것은 그 안에 담긴 것을 확인하는 일입니다.
[릴리스 페이지](https://github.com/songyb111-gachon/codex-auto-resume-windows/releases)에서 설치 마법사와 그 옆에
공개된 `.sha256` 파일을 내려받습니다. 아직 실행하지 마세요. 저장한 폴더에서 PowerShell로 다음을 합니다.

1. **옆에 공개된 `.sha256`과 비교합니다.**

   ```powershell
   $hash = (Get-FileHash .\CodexAutoResume-Setup-vX.Y.Z.exe -Algorithm SHA256).Hash
   $hash -eq ((Get-Content .\CodexAutoResume-Setup-vX.Y.Z.exe.sha256 -Raw) -split '\s+')[0]
   ```

2. **GitHub CLI가 있다면 빌드 출처(provenance)를 확인합니다.** 아래 압축 파일 목록의 4단계와 같은
   방법입니다. 릴리스 하나의 attestation은 그 릴리스가 공개하는 모든 파일을 담고 있으며, 설치 마법사도
   그 안에 있습니다. 두 판의 압축 파일과 두 판의 설치 마법사가 모두 들어 있습니다.

   ```powershell
   gh attestation verify .\CodexAutoResume-Setup-vX.Y.Z.exe `
       --repo songyb111-gachon/codex-auto-resume-windows `
       --signer-workflow songyb111-gachon/codex-auto-resume-windows/.github/workflows/release.yml `
       --source-ref refs/tags/vX.Y.Z
   ```

   고급판 설치 마법사라면 같은 명령에 `.\CodexAutoResume-Advanced-Setup-vX.Y.Z.exe`를 넣습니다.

그다음 더블클릭합니다. 코드 서명이 없으므로 SmartScreen이 *Windows의 PC 보호*(Windows protected your PC)
창을 띄울 수 있습니다. **추가 정보**를 누른 뒤 **실행**을 누릅니다([코드 서명](#코드-서명) 참고).

`scripts/release.json`은 설치 마법사가 아니라 압축 파일의 다이제스트를 고정하므로, 압축 파일 목록의
3단계에 해당하는 것은 여기에 없습니다. 설치 마법사를 그 고정값에 이어 주는 것은 그 안에 담긴 압축
파일입니다. 그 태그를 체크아웃하고, 공개된 압축 파일과 설치 마법사, 설치 마법사의 `.sha256`을 `build/dist`에 둔 채
`python build/make_setup.py --check`를 실행하면, 설치 마법사에서 압축 파일을 꺼내 옆의 압축 파일과 바이트
단위로 비교하고, 그 압축 파일로 설치 마법사를 다시 빌드해 둘을 비교합니다
([릴리스를 직접 다시 빌드하기](#릴리스를-직접-다시-빌드하기) 참고). 그러고 나면 압축 파일 자신의
다이제스트가 3단계에서 비교하는 바로 그 값입니다. 고급판의 두 파일이라면 `--edition advanced`를 붙입니다.

설치 마법사는 담고 있는 압축 파일을 함께 컴파일된 SHA-256과 대조하고, 다르면 멈춥니다. 이것은 손상된
다운로드나 디스크를 잡아낼 뿐, 바꿔치기된 파일은 잡아내지 못합니다. 안의 압축 파일을 바꿀 수 있는
사람이라면 옆의 다이제스트도 바꿀 수 있기 때문입니다. 이 프로젝트가 공개한 그 파일인지는 위의 확인이
알려 줍니다. 설치 마법사가 생기기 전에 공개된 릴리스에는 설치 마법사가 없으며, 그 압축 파일은 아래와 같이
확인합니다.

## 내려받은 압축 파일을 풀기 전에

[릴리스 페이지](https://github.com/songyb111-gachon/codex-auto-resume-windows/releases)에서
`CodexAutoResume-vX.Y.Z-win-x64.zip`과 그 옆에 공개된 `.sha256` 파일을 내려받습니다. 아직 아무것도
풀지 마세요. 저장한 폴더에서 PowerShell로 다음을 합니다.

1. **압축 파일의 해시를 구합니다.**

   ```powershell
   (Get-FileHash .\CodexAutoResume-vX.Y.Z-win-x64.zip -Algorithm SHA256).Hash
   ```

   `Get-FileHash`는 다이제스트를 대문자로 출력하고, 공개된 값은 소문자입니다. 대소문자를 무시하고
   비교하세요. PowerShell의 `-eq`는 원래 대소문자를 구분하지 않으므로, 아래의 비교는 모두 `True`나
   `False`를 출력합니다.

2. **압축 파일 옆에 공개된 `.sha256`과 비교합니다.**

   ```powershell
   $hash = (Get-FileHash .\CodexAutoResume-vX.Y.Z-win-x64.zip -Algorithm SHA256).Hash
   $hash -eq ((Get-Content .\CodexAutoResume-vX.Y.Z-win-x64.zip.sha256 -Raw) -split '\s+')[0]
   ```

   릴리스 페이지에도 각 asset 옆에 SHA-256 다이제스트가 표시됩니다. GitHub가 저장하고 있는 파일에서
   계산한 값이며, 같은 값이어야 합니다.

3. **`main`에 고정된 그 버전의 다이제스트와 비교합니다.**
   [main 브랜치의 `scripts/release.json`](https://github.com/songyb111-gachon/codex-auto-resume-windows/blob/main/scripts/release.json)을
   열고, `sha256` 표에서 앞의 `v`를 뺀 버전 번호를 찾습니다. 고급판 압축 파일이라면 `advanced` 안의
   `sha256` 표에서 찾으며, 이 표는 v0.6.11부터 시작합니다. 한 버전은 같은 커밋에서 두 표에 함께
   고정됩니다. 그다음:

   ```powershell
   $hash -eq '<X.Y.Z에 적힌 값>'
   ```

   반드시 `main`에서 읽으세요. 압축 파일에는 `release.json` 자체가 들어 있으므로 자기 다이제스트를
   담을 수 없습니다. 고정값은 릴리스가 공개된 뒤에 커밋되므로, 그보다 먼저 커밋된 태그 시점의 사본에도
   그 버전의 다이제스트가 없습니다(있더라도 `null` 자리표시자이고, bootstrap은 이것을 항목이 없는 것으로
   봅니다). v0.5.0과 v0.5.1은 항목이 아예 없습니다. 이 단계들 뒤의 설명을 보세요.

4. **[GitHub CLI](https://cli.github.com/)가 있다면 빌드 provenance를 확인합니다.**

   ```powershell
   gh attestation verify .\CodexAutoResume-vX.Y.Z-win-x64.zip `
       --repo songyb111-gachon/codex-auto-resume-windows `
       --signer-workflow songyb111-gachon/codex-auto-resume-windows/.github/workflows/release.yml `
       --source-ref refs/tags/vX.Y.Z
   ```

   정확히 이 파일의 다이제스트에 대한 attestation이 있고, 그것이 이 저장소에서 태그 `vX.Y.Z`에 대한
   `.github/workflows/release.yml` 실행이 서명한 것일 때에만 성공합니다. `--signer-workflow`와
   `--source-ref`가 없으면 이 명령은 저장소 안의 어떤 워크플로 실행에서, 어떤 브랜치나 태그에 대해
   만들어진 attestation이든 받아들입니다. v0.5.4 이후의 모든 압축 파일에는 attestation이 있습니다.

   attestation에는 커밋도 하나 적혀 있습니다. 태그 push로 공개된 압축 파일이라면 그것이 실제로 빌드된 커밋입니다. v0.5.0부터 여덟 개 릴리스의 압축
   파일을 모두 빌드한 예전의 단일 작업 워크플로는 수동 실행으로도 공개할 수 있었습니다. 그 워크플로 가운데 attestation을 기록하는
   버전(v0.5.4부터)에서는, 그 버전에 아직 asset이 없을 때 태그에 대해 시작한 실행이 `plugin.json`에 그 태그의 버전이 적힌 ref라면 어느
   것이든 빌드해 공개하고 attestation을 기록할 수 있었습니다. 어떤 이벤트가 그 실행을 시작했는지는 attestation에 기록됩니다. v0.6.0부터의
   워크플로는 태그 push일 때만 공개하며, 이 변경은 v0.6.0에서 새로 들어왔습니다.

   **GitHub CLI가 없다면** 같은 증명을 `sigstore-python`으로 확인할 수 있고, 여기서 쓴 것도
   그것입니다. 쓰고 버릴 가상 환경에 설치한 뒤, 직접 잰 해시에 대한 번들을 받아 검증하면 됩니다.

   ```powershell
   py -3 -m venv .\sigstore-venv
   .\sigstore-venv\Scripts\python.exe -m pip install sigstore
   $digest = (Get-FileHash .\CodexAutoResume-vX.Y.Z-win-x64.zip -Algorithm SHA256).Hash.ToLower()
   $url = "https://api.github.com/repos/songyb111-gachon/codex-auto-resume-windows/attestations/sha256:$digest"
   (Invoke-WebRequest $url -UseBasicParsing).Content |
       ConvertFrom-Json | ForEach-Object { $_.attestations[0].bundle } |
       ConvertTo-Json -Depth 40 | Set-Content bundle.sigstore.json -Encoding utf8
   .\sigstore-venv\Scripts\python.exe -m sigstore verify identity `
       --bundle bundle.sigstore.json `
       --cert-identity "https://github.com/songyb111-gachon/codex-auto-resume-windows/.github/workflows/release.yml@refs/tags/vX.Y.Z" `
       --cert-oidc-issuer "https://token.actions.githubusercontent.com" `
       .\CodexAutoResume-vX.Y.Z-win-x64.zip
   ```

   `gh attestation verify`가 묻는 것과 같은 질문을 다른 길로 묻습니다. 수명이 짧은 Fulcio 인증서로
   만든 서명, 그 인증서가 Sigstore 뿌리까지 이어지는 사슬, 거기 박힌 인증서 투명성 타임스탬프,
   그리고 Rekor 투명성 로그의 항목입니다. v0.6.0에서는 넷 다 통과했고,
   [`docs/evidence/attestation-verified-2026-09-13.json`](https://github.com/songyb111-gachon/codex-auto-resume-windows/blob/main/docs/evidence/attestation-verified-2026-09-13.json)이
   그 실행을 기록하고 있습니다. 인증서가 담고 있던 신원, 검사가 헛돌지 않음을 보이려고 쓴 변조 대조
   아홉 가지, 그리고 그래도 알려 주지 않는 세 가지가 적혀 있습니다. Sigstore 뿌리는 처음 쓸 때
   그대로 믿는다는 것, 번들에 별도의 타임스탬프 기관이 없다는 것, 그리고 증명이 말하는 것은 어떤
   워크플로가 이 바이트를 만들었다는 것이지 그 워크플로가 자기가 말하는 것을 만든다는 것은 아니라는
   것입니다.

직접 한 확인이 모두 일치할 때에만 압축을 풀고 `Install.cmd`를 실행하세요. 하나라도 어긋나면 풀지
마세요. 파일을 지우고, 버전과 얻은 값을 적어 이슈를 열어 주세요.

접미사가 붙은 태그로 내는 사전 릴리스(`vX.Y.Z-alpha` 같은 것)도 고정 표에 넣지 않습니다. 일부러 그렇게 합니다.
표의 열쇠는 릴리스이고, `releases/latest`는 사전 릴리스를 답하지 않기 때문입니다. v0.6.11부터 대시보드의
업데이트 확인은 더 새로운 사전 릴리스를 제안할 수 있으며, 사용자가 예라고 답할 때만 옆에 공개된 `.sha256`과
대조해 설치합니다. 위 목록의 1단계를 대신 해 주는 셈입니다. 사전 릴리스는 1, 2, 4단계가 확인의 전부이며, 4단계에서는 `--source-ref refs/tags/vX.Y.Z-alpha`처럼 적고,
3단계는 해당하지 않습니다.

대시보드 진단 페이지의 *다른 버전 설치...*도 고른 버전을 같은 방법으로 확인합니다. 설치된 사본의
`scripts/release.json`에 그 판과 그 버전의 다이제스트가 고정되어 있으면(그 파일은 지금 버전보다 먼저 공개된
릴리스들의 고정값을 담고 있습니다) 그것과, 없으면 옆에 공개된 `.sha256`과 대조하며 어느 쪽인지 말합니다. 둘 다
없이 공개된 버전은 흐리게 표시되고 가져오지 않습니다. 그다음 압축 파일은 아래의 내용 확인을 모두 거치며, 그것을
모두 통과하기 전에는 그 안의 어떤 것도 실행하지 않고 상태도 바꾸지 않습니다. 이것도 attestation은 확인하지
않습니다.

v0.5.0과 v0.5.1은 `sha256` 고정 표보다 먼저 나왔으므로 항목이 없습니다. 이 두 버전에는 `.sha256`과
릴리스 페이지의 다이제스트만 적용됩니다(attestation도 없습니다). 그 밖에 릴리스 페이지에는 있지만
표에 없는 버전은 최근에 공개되어 고정 커밋이 아직 들어오지 않은 것입니다. 그 커밋을 기다리거나, `.sha256`과 attestation이
각각 무엇을 증명하고 무엇을 증명하지 못하는지 알고서 그 둘에 기댈 수 있습니다.

| 확인 | 알 수 있는 것 | 알 수 없는 것 |
| --- | --- | --- |
| 압축 파일 옆의 `.sha256` | 다운로드가 온전하다는 것. GitHub가 제공하는 바로 그 파일을 받았습니다. | 누가 그것을 올렸는지. 압축 파일과 같은 곳에서 오므로, 바뀐 압축 파일은 그에 맞게 바뀐 `.sha256`과 함께 올 수 있습니다. |
| 릴리스 페이지의 다이제스트 | 같은 것. 다만 워크플로가 아니라 GitHub가 계산한 값입니다. | 같습니다. |
| `main`의 `release.json`에 고정된 다이제스트 | 공개 후 관리자가 기록한 바로 그 파일이라는 것. 릴리스 파일이 아니라 저장소 이력 속의 커밋이라는 별도의 경로로 기록됩니다. 바꾸려면 `main`에 커밋이 하나 더 필요하고, 쓰기 권한이 있는 누군가가 force-push로 이력을 다시 쓰지 않는 한 그 커밋은 이력에 보입니다. `main`은 force push와 삭제를 거부하지만(2026-10-10부터의 저장소 규칙 집합) 관리자가 그것을 풀 수는 있고, 그러면 이력이 아니라 저장소 설정에 보입니다. | 그 파일이 태그된 소스에서 빌드되었다는 것. 관리자는 공개된 파일에서 다이제스트를 가져왔습니다. |
| 4단계의 옵션을 붙인 `gh attestation verify` | 이 저장소에서 그 태그에 대해 실행된 릴리스 워크플로가 그 파일을 빌드했다는 것. 태그 push로 공개된 압축 파일이라면 attestation에 적힌 커밋에서 빌드되었습니다. 예전의 단일 작업 워크플로는 태그에 대해 수동으로 실행해, `plugin.json`에 그 버전이 적힌 다른 ref를 빌드한 경우에도 공개할 수 있었고, 어떤 이벤트가 그 실행을 시작했는지는 attestation에 기록됩니다. | 그 커밋에 원하는 내용이 들어 있는지. |
| 직접 다시 빌드하기 | 태그에 `build/normalize_pe.py`가 들어 있는 릴리스라면, 그 바이트가 태그된 소스에서 나온다는 것. | v0.5.0부터 여덟 개 릴리스에는 어느 것에도 쓸 수 없습니다. 그 태그 중 어디에도 그 파일이 없기 때문입니다. 아래의 [한계](#다시-빌드해서-지금-알-수-있는-것과-없는-것)를 보세요. |

## 플러그인 경로가 대신 확인하는 것

Codex에서 설치하면 플러그인의 `scripts/bootstrap.ps1`이, 압축 파일 안의 무엇이든 실행하기 전에 스스로
다음을 확인합니다.

- v0.6.11부터는 설치된 판의 압축 파일을 그 판의 이름으로 가져와 그 판의 고정값과 대조합니다. 업데이트는
  설치된 판 안에 머뭅니다. 다른 판의 압축 파일은 거부합니다. 표준판을 요청했는데 고급판 패키지의 무엇이라도
  들어 있는 압축 파일, 고급판을 요청했는데 그 패키지가 없는 압축 파일입니다. 다른 판으로 옮기는 것은 사람이
  요청하는 재설치이며, 무엇이든 가져오기 전에 그렇다고 알립니다.
- URL 형태 하나로만 내려받습니다. `scripts/release.json`의 상수와 플러그인 자신의 매니페스트에 적힌
  버전으로 만듭니다. "latest"는 없고, 사용자가 입력한 어떤 것도 URL의 일부가 되지 않습니다.
- TLS 1.2 이상의 HTTPS를 쓰고, 리디렉션을 거친 최종 호스트가 `github.com`,
  `objects.githubusercontent.com`, `release-assets.githubusercontent.com` 중 하나가 아니면 다운로드를
  거부합니다.
- 압축 파일의 SHA-256을 플러그인이 가진 `scripts/release.json` 사본에 고정된 다이제스트와 비교합니다.
  GitHub 마켓플레이스에서 추가한 플러그인은 Codex가 그것을 마지막으로 가져왔을 때 `main`에 있던
  고정값을 갖습니다. 고정 커밋이 들어오기 전에 추가했다면 `.sha256`으로 대신 확인하고, 그렇다고
  알립니다. 설치는 어느 경로로 하든 보통 설치된 사본에서 플러그인을 다시 등록하는데, 그 사본의
  `release.json`은 압축 파일에서 나온 것이라 자기 버전의 다이제스트를 담을 수 없습니다. 그 사본을 통해
  나중에 `-Force`나 `-ArchivePath`로 실행하면 `.sha256`으로 대신 확인하거나 아무것과도 대조하지 않고,
  그렇다고 알립니다.
- 모든 릴리스에 반드시 들어 있어야 하는 파일(`runtime\python.exe`, MCP 서버의 파일과 그 런처 및 `.mcp.json`, 설정 창,
  플러그인 매니페스트, setup 스크립트, 설치 프로그램, `Install.cmd`. v0.6.26 이후로 `runtime\python.exe`는
  car-legacy의 대역 프로그램이고, 서버와 setup 스크립트의 `.py` 파일은 내용 없는 자리 표시 파일이며, 설치된 모든
  버전의 부트스트랩이 요구하므로 남아 있습니다)이 있는지, 페이로드 루트에 설정 창과 그 아이콘만
  있고 다른 것은 없는지(설치 프로그램이 그 루트를 설치 홈으로 복사하기 때문입니다), 안에 든
  매니페스트가 이 제품의 이 버전을 가리키는지, 풀 때 폴더 바깥으로 빠져나가는 항목이 없는지
  확인합니다.
- 어느 단계에서든 실패하면 멈추고, 스크립트는 그다음 내려받은 파일의 작업 사본을 지웁니다.

attestation은 확인하지 않습니다. 이미 설치된 버전과 같으면 `-Force`를 주지 않는 한 아무것도 내려받지
않고 설치 단계만 다시 실행합니다.

압축 파일을 직접 내려받았고 플러그인도 있다면, 같은 스크립트에 `-ArchivePath`로 그 파일을 건넬 수
있습니다. 그 버전에 고정된 다이제스트가 있으면 그것과 대조합니다. 설치가 등록한 플러그인 사본에서는
설치된 버전에 고정값이 없습니다(위 참고). 고정값이 없으면 로컬 파일에는 가져올 공개 체크섬이
없으므로, 스크립트는 SHA-256을 아무것과도 대조하지 않았다고 출력하고 내용 검사만 적용됩니다.
이미 설치된 버전과 같으면 `-Force`도 함께 주지 않는 한 스크립트는 그 파일을 전혀 쓰지 않고 설치 단계만 다시
실행합니다. 스크립트에 대한 자세한 내용은 [docs/PLUGIN.md](PLUGIN.md)에 있습니다.

## v0.6.2에서 v0.6.3으로 올리기

v0.6.3의 압축 파일도 다른 것과 똑같이, 풀기 전에 위의 단계대로 v0.6.3 자신의 파일과 값으로
확인합니다. `main`에 고정된 v0.6.2의 값은 v0.6.2의 파일만 보증할 뿐 다른 것은 보증하지 않습니다. v0.6.3은
공개되었고 그 고정값도 커밋되었으므로 3단계에는 견줄 다이제스트가 있고, v0.6.4, v0.6.5, v0.6.6, v0.6.7, v0.6.8, v0.6.9, v0.6.10, v0.6.11, v0.6.12, v0.6.13, v0.6.14, v0.6.15, v0.6.16, v0.6.17, v0.6.18, v0.6.19, v0.6.20, v0.6.21, v0.6.22, v0.6.23, v0.6.24, v0.6.25와
이번 릴리스, 그리고 그 고정값들도 마찬가지입니다. 막 공개된 릴리스는 한동안 고정값이 없습니다. 그 고정값이 커밋되기 전까지 3단계에는
그 압축 파일과 견줄 것이 없고, 그것은 아래의 [새 릴리스에는 한동안 고정값이 없습니다](#확인되지-않은-것)가
말하는 경우입니다.

v0.6.2에서는 두 경로가 있고, 둘 다 `--keep-state`를 붙인 같은 설치 프로그램으로 끝납니다. 압축 파일을
풀어 `Install.cmd`를 실행하는 것, 그리고 v0.6.2가 검증 단계를 고친 대시보드의 업데이트 단추입니다.
아직 v0.6.0이나 v0.6.1에 있는 설치본은 내려받은 것을 검증하지 못하던 업데이트 스크립트를 가지고
있으므로, 평범하게 압축 파일을 설치해서 올리세요.

v0.6.3은 기본값 하나를 일부러 바꿉니다. 작업을 이어 가려고 보내는 메시지는 중단 종류마다 고정된
영어 문장 하나였고, 올린 뒤에는 이어서 하기 언어로 쓴 기본 메시지가 됩니다. 영어 시스템에서는 거의 같게
읽힙니다.

### 설치한 뒤에 볼 것

검증은 그 파일이 이 프로젝트가 공개한 것이라고 말할 뿐, 새로 들어온 부분이 제대로 동작한다고 말하지는
않습니다. v0.6.3은 복구가 무엇을 결정하는지가 아니라 제품이 무엇을 말하고 보여 주는지를 바꾸므로,
손으로 몇 분 들여 볼 만합니다. 인수 중에 각 확인을 어떻게 하고 어디에 적는지는
[LIVE_ACCEPTANCE.md](LIVE_ACCEPTANCE.md)에 있습니다.

- **화면 언어**(설정 → 일반): 시스템이 아닌 선택을 창, 팝업, 알림, 패널이 모두 쓰고, 워처가 다시 시작한
  뒤에도, 다시 로그인한 뒤에도 그 선택이 남아 있습니다.
- **메시지 스타일**과 **미리보기**(설정 → 이어서 하기 메시지): 미리보기는 저장하기 전의 선택을 따라
  바뀌고, 아무것도 저장하지 않습니다.
- **직접 입력**: `{reason}`을 쓴 메시지는 받아들여지고 입력한 그대로 미리 보입니다. 허용된 다섯 가지
  밖의 자리표시자는 이름을 들어 거절되고 아무것도 바꾸지 않습니다. 한 중단 종류의 메시지를 비워 두면
  모든 중단에 쓰는 메시지로, 그다음 기본 메시지로 대신합니다.
- **대기 중**: 작업의 **자동 재개** 스위치는 그 작업만 바꾸고, 먼저 바뀐 작업에 대한 클릭은
  거절되어 아무것도 바꾸지 않습니다. **모두 취소**는 기다리는 복구를 모두 취소하되 어떤 대화도 끄지
  않습니다.
- **머리글**은 워처가 무엇을 하는지 말하고, **움직임 줄이기**(설정 → 모양)는 머리글과 팝업의
  애니메이션을 멈춥니다.
- **알림 영역 아이콘**: 한 번 클릭하면 작은 창이 열리고 한 번 더 클릭하면 닫힙니다. 다른 곳을 클릭하거나
  Esc를 누르면 닫힙니다. 그 스위치는 먼저 바뀐 작업을 거절하고, **대시보드 열기**는 창을 엽니다.
  Windows 탐색기를 다시 시작하면 아이콘이 돌아옵니다.
- **알림**: 중단 알림에 **대시보드 열기**가 있고, 그것은 대기 중 페이지를 열 뿐 아무것도 취소하지 않습니다.
- **Codex 안의 패널**: 패널의 미리보기가 대시보드의 것과 같고, 직접 입력 메시지는 거기에 보이지만 바꿀
  수 없습니다.

이것들은 버려도 되는 대화에서 하세요. 알림 확인에는 실제 중단이 필요합니다.
[LIVE_ACCEPTANCE.md](LIVE_ACCEPTANCE.md)대로 일시적 중단을 만들고, 사용량 한도는 절대 꾸며 내지
마세요. 어떤 상황도 Codex의 데이터베이스나 이 제품의 상태를 고쳐서 만들지 말고, 클릭은 스크립트가
아니라 직접 하세요.

## 릴리스를 직접 다시 빌드하기

다시 빌드하기는 공개된 압축 파일을 그 태그의 소스가 만들어 내는 것과 비교합니다. 일치할 수 있는 것은 태그에 `build/normalize_pe.py`가 들어 있는
릴리스뿐이고, v0.5.0부터 여덟 개 릴리스 중에는 그런 것이 없습니다. 재현 가능한 빌드 - `build/normalize_pe.py`, CRLF 체크아웃, 릴리스
워크플로의 두 번째 빌드 - 는 v0.6.0에서 새로 들어왔습니다. v0.5.0부터 v0.5.7까지 여덟 개
릴리스의 모든 압축 파일은 예전의 단일 작업(job) 릴리스 워크플로가 빌드했습니다. 그 워크플로는 action을 고정된 커밋이 아니라 움직이는 태그로 참조했고, 그 실행
파일에는 어떤 재빌드로도 재현되지 않는 빌드 시각과 무작위 GUID가 찍혀 있습니다. 그런 릴리스에는 위의 다이제스트 확인이 적용되고, attestation 확인은
v0.5.4부터 적용됩니다(v0.5.0과 v0.5.1에는 고정된 다이제스트가 없습니다).

태그에 `build/normalize_pe.py`가 있는 릴리스라면 다음이 필요합니다. v0.6.26 이후로는 제품을 Rust로도
빌드하므로, 그런 릴리스를 다시 빌드하려면 [v0.6.26보다 나중 릴리스 다시 빌드하기](#v0626보다-나중-릴리스-다시-빌드하기)에
적은 것도 필요합니다.

- .NET Framework 4.8이 있는 Windows 10 또는 11. 빌드는 그 C# 컴파일러를 씁니다. Windows 11과 Windows
  10 버전 1903 이상에는 들어 있습니다. LTSC 2019 같은 그보다 오래된 Windows 10 빌드에는 4.7.2가 들어
  있으므로, 다이제스트를 비교하려면 먼저 4.8을 설치하세요.
- Git.
- `PATH`에 있는 Python. 빌드는 Python 3.13 이상에서 되지만, 다이제스트를 비교하려면 그 태그의
  릴리스 워크플로가 쓴 계열의 Python을 쓰세요(v0.6.19-beta.3부터는 3.14, 그보다 앞선 태그는 3.13).
  압축 파일은 `build/make_release.py`를 실행하는 Python의 `zipfile`과 `zlib` 모듈이 쓰는데,
  Windows에서 Python 3.14 이상은 다른 zlib 구현(zlib-ng)을 쓰므로, 3.13으로 한 빌드와 3.14로 한 빌드는
  똑같은 파일들로 서로 다른 압축 파일을 만듭니다.
  `python -c "import zlib; print(zlib.ZLIB_RUNTIME_VERSION)"`는 사용 중인 Python의 zlib를 출력합니다.
  3.13에서는 `1.3.1`, 3.14에서는 `1.3.1.zlib-ng`입니다. 그 태그의 `release.yml`은 설치하는 Python을 정확히
  적습니다(지금의 워크플로는 3.14.10). 다이제스트를 비교할 때는 그 버전을 쓰세요.

관리자 권한은 필요하지 않습니다. v0.6.26까지 빌드는 함께 넣을 embeddable Python을 python.org에서 내려받고, 그
SHA-256이 `build/make_release.py`에 적힌 값과 다르면 거부합니다. 이어서 그 사본에서 제품이 쓰지 않는 것을
`build/runtime_keep.json`의 목록대로 덜어 내고, 남은 것으로는 준비된 코드의 모듈을 하나라도 불러올 수 없으면 멈춥니다.
그래서 그런 압축 파일에 든 `python.exe`, `pythonw.exe`와 DLL은 python.org의 파일 그대로이고, 표준 라이브러리 ZIP은
python.org의 것보다 모듈이 적으며 다시 압축된 것입니다.

### v0.6.26보다 나중 릴리스 다시 빌드하기

v0.6.26 이후의 릴리스 압축 파일은 Rust 모양의 것입니다(`build/make_release.py --rust`가 실행하는
`build/rust_release.py`). 두 Rust 작업 공간(`rust/`와 `advanced/rust/`)에서 나온 Rust 코어의 프로그램과
`car_core.dll`, `build/make_gui.ps1`이 만든 설정 창과 워처 호스트, 그리고 플러그인 트리와 데이터가 들어 있습니다.
Python 인터프리터는 더는 내려받지도 함께 넣지도 않습니다. 위에 적은 것 말고도 다음이 필요합니다.

- rustup. 작업 공간마다 `rust-toolchain.toml`이 도구 모음(Rust 1.100.0, 대상 `x86_64-pc-windows-msvc`)을 고정하며,
  릴리스 워크플로처럼 `rust\`와 `advanced\rust\`에서 `rustup toolchain install`을 실행하면 설치됩니다.
- Microsoft C++ 빌드 도구(MSVC). Rust의 Windows 대상은 그 `link.exe`로 링크합니다. 설치에는 관리자 권한이 필요할
  수 있지만 빌드에는 필요하지 않습니다. MSVC 링커 빌드가 다르면 바이트도 다르므로, 다이제스트를 비교하려면 태그를
  빌드할 때 GitHub의 `windows-latest` 이미지에 있던 것이 필요합니다.
- `tools/rustflags.sh`(검사하는 빌드가 모두 쓰는 빌드 플래그)를 실행할 Git Bash.

그런 다음 태그를 새로 clone한 사본에서, 릴리스 워크플로처럼 두 작업 공간을 먼저 빌드하고(`build/make_gui.ps1`이
표준 작업 공간의 빌드에서 MCP 런처를 가져다 놓습니다), 이어서 창, 그다음 압축 파일을 빌드합니다.

```powershell
bash -c "cd rust && . tools/rustflags.sh release && cargo build --release --locked"
bash -c "cd advanced/rust && . tools/rustflags.sh release && cargo build --release --locked"
powershell -ExecutionPolicy Bypass -File build/make_gui.ps1
powershell -ExecutionPolicy Bypass -File build/make_gui.ps1 -Edition advanced
python build/make_release.py --edition standard --rust --version X.Y.Z --output build/dist --setup
python build/make_release.py --edition advanced --rust --version X.Y.Z --output build/dist --setup
python build/edition_audit.py --rust --dist build/dist --version X.Y.Z --rebuild --setups
Get-Content .\build\dist\CodexAutoResume-vX.Y.Z-win-x64.zip.sha256
```

판 감사의 `--rebuild`는 표준판 압축 파일을 `advanced/`를 지운 `git archive`에서 다른 폴더에 다시 빌드해 같은 파일이어야
한다고 확인하며, 시간이 걸립니다.

### v0.6.26 이전 릴리스 다시 빌드하기

새로 clone해서 시작하세요. 압축 파일에는 소스 파일이 들어가므로 그 줄 끝도 압축 파일 바이트의
일부이고, 기존 작업 트리는 다른 설정으로 체크아웃되었을 수 있습니다([아래](#빌드를-재현-가능하게-만드는-방법) 참고).

```powershell
git clone --branch vX.Y.Z --depth 1 https://github.com/songyb111-gachon/codex-auto-resume-windows.git
cd codex-auto-resume-windows
git rev-parse HEAD
powershell -ExecutionPolicy Bypass -File build/make_gui.ps1
python build/make_release.py
Get-Content .\build\dist\CodexAutoResume-vX.Y.Z-win-x64.zip.sha256
```

`git rev-parse HEAD`는 빌드한 커밋을 출력하며, attestation에 적힌 커밋과 같아야 합니다. 마지막 줄은
공개된 `.sha256`, 그리고 `main`에 고정된 다이제스트와 같아야 합니다. 같다면 공개된 압축 파일은 정확히
그 소스가 만들어 내는 것입니다.

설치 마법사를 공개하는 릴리스라면 `build/make_release.py`는 압축 파일 옆에
`CodexAutoResume-Setup-vX.Y.Z.exe`도 그 압축 파일을 담아 컴파일해 쓰고, 그 `.sha256`도 따로 씁니다. 이것도
공개된 것과 같아야 합니다. 대신 공개된 설치 마법사를 공개된 압축 파일과 맞춰 보려면, 둘을 설치 마법사의
`.sha256`과 함께 `build\dist`에 두고 `python build/make_setup.py --check`를 실행합니다. 설치 마법사에서 압축
파일을 꺼내 옆의 압축 파일과 바이트 단위로 비교하고, 설치 마법사를 그 `.sha256`과 비교하고, 그 압축 파일로
설치 마법사를 다시 빌드해 둘을 비교합니다. 릴리스 워크플로도 공개하기 전에 같은 확인을 합니다.

v0.6.11부터 나온 릴리스의 고급판도 같은 방법으로 비교하되, 고급판의 창과 압축 파일도 빌드합니다.

```powershell
powershell -ExecutionPolicy Bypass -File build/make_gui.ps1 -Edition advanced
python build/make_release.py --edition advanced
Get-Content .\build\dist\CodexAutoResume-Advanced-vX.Y.Z-win-x64.zip.sha256
python build/edition_audit.py
```

마지막 명령은 릴리스 워크플로가 무엇이든 공개하기 전에 실행하는 증명입니다. `build\dist`의 두 압축 파일과 두
설치 마법사를 읽어, 표준판 쪽에 고급판의 것이 하나도 없다는 것, `advanced/`를 지우고 다시 만든 표준판 압축 파일이
같은 파일이라는 것, 표준판의 모든 항목이 고급판 압축 파일에 바뀌지 않은 채 들어 있다는 것을 확인합니다. 그러려고
표준판을 다시 빌드하므로, 릴리스 빌드에 필요한 것이 모두 필요합니다.

`build/make_gui.ps1`은 사용한 컴파일러(버전이 적힌 `compiler` 줄)와 빌드한 각 실행 파일의 SHA-256을 출력합니다. 저장소 Actions
탭에 있는 릴리스 실행 로그에도 GitHub가 그 실행의 로그를 보관하는 동안에는 같은 줄이 있습니다. 보관 기간은 저장소의 보존 기간(따로 정하지 않았다면 90일)이고,
GitHub는 그 로그를 로그인한 사용자에게만 보여 줍니다. 그 로그에서는 실행 파일을 두 번째로 빌드하는 단계가 각각의 다이제스트를 다시 출력합니다. 이것들을 비교하면
차이가 컴파일된 두 프로그램에 있는지, 다른 곳에 있는지 알 수 있습니다. 이 줄들과 두 번째 빌드는 v0.6.0에서 새로
들어왔고, v0.5.0부터 v0.5.7까지를 빌드한 실행은 각 실행 파일의 크기만 출력하고, `compiler` 줄도 실행 파일 다이제스트도 없습니다.

### 빌드를 재현 가능하게 만드는 방법

아래 내용은 v0.6.0에서 새로 들어왔습니다.

- Windows에 기본 포함된 C# 컴파일러에는 `/deterministic` 스위치가 없습니다. 같은 소스를 두 번 빌드하면,
  측정한 바로는 정확히 두 필드가 다릅니다. PE 헤더의 타임스탬프와, 모듈에 무작위로 찍히는 버전 GUID(MVID)입니다.
  `build/normalize_pe.py`가 타임스탬프를 상수로, GUID를 모듈 자신의 내용에서 얻은 값으로 바꿉니다.
  구조 검사를 통과하지 못한 파일, 예를 들어 디버그 디렉터리나 PE 체크섬이 있는 파일은 거부합니다.
  긴 문자열 `switch`가 만들어 내는, 컴파일러가 무작위 GUID로 이름 붙인 클래스가 든 실행 파일도
  거부하므로, 그런 빌드는 다시 빌드해도 맞출 수 없는 바이트를 내놓는 대신 실패합니다.
- `build/make_release.py`는 파일 순서, 항목 타임스탬프, 압축 수준을 고정해 압축 파일을 쓰고, 빌드한
  기기의 경로를 하나도 넣지 않습니다. 그래도 압축된 바이트는 그것을 실행하는 Python의 zlib에서
  나옵니다.
- `.gitattributes`가 기기의 Git 설정과 상관없이 모든 텍스트 파일을 CRLF로 체크아웃하므로, 압축 파일에
  들어가는 소스 파일의 줄 끝은 새로 한 체크아웃이라면 어디서나 같습니다. 저장소 자체에는 LF로
  저장됩니다.
- 릴리스 워크플로는 실행 파일을 두 번 빌드하고, 두 빌드가 다르면 더 진행하지 않습니다.
- v0.6.26 이후의 Rust 바이너리: 작업 공간마다 도구 모음과 의존성을 고정하고(`rust-toolchain.toml`, `Cargo.lock`,
  `--locked`), `tools/rustflags.sh release`가 `/Brepro`(링크 타임스탬프 없음)로, PDB 없이 링크하며 빌드 폴더와
  cargo·rustup 홈의 경로를 다시 매기므로, 빌드한 기기의 경로가 바이트에 들어가지 않습니다. 릴리스 빌드의 판 감사는
  표준판 압축 파일을 다른 폴더에서 한 번 더 빌드해 같은 파일이 아니면 더 진행하지 않습니다.

### 다시 빌드해서 지금 알 수 있는 것과 없는 것

한 커밋을 새로 clone한 사본 두 개에서, 같은 기기와 같은 컴파일러, 같은 Python으로 빌드했더니 실행
파일을 포함해 바이트 하나까지 똑같은 압축 파일이 나왔습니다. v0.6.0부터는 두 번째 결과가, 그것도
더 강한 결과가 있습니다. GitHub의 runner가 공개한 압축 파일과, 다른 Windows 기기에서 그 태그를 새로
clone해 다시 빌드한 압축 파일의 SHA-256이 같았습니다. 안에 든 파일들만이 아니라 ZIP 전체가 같았습니다.

실행 로그에 runner의 컴파일러가 찍혀 있고, 다시 빌드한 기기의 것과 같은 내장 빌드였습니다. 양쪽 다
`4.8.9221.0 built by: NET481REL1LAST_25H2`입니다. 그러니까 이것은 **같은 도구 사슬로, 기기를 건너**
일치한 것입니다. 기기와 Windows 빌드는 달랐고(Windows Server 2025와 Windows 11), 컴파일러 빌드는
같았습니다. 실행 파일 둘이 그 실행이 찍어 둔 해시와 맞았고, 그다음 압축 파일 전체가 맞았습니다.

여기서 일부러 주장하지 않는 것이 하나 있습니다. 결과는 Windows에 기본 포함된 컴파일러의 빌드에
달려 있고 그것은 Windows 설치마다 다를 수 있는데, 서로 *다른* 컴파일러 빌드 둘은 아직 견주어 본
적이 없습니다. 그러니 이 결과가 말하는 것은 이 두 빌드가 일치했다는 것이지, 어떤 Windows 기기에서나
그러리라는 것이 아닙니다.
[`docs/evidence/reproducible-build-2026-09-13.json`](https://github.com/songyb111-gachon/codex-auto-resume-windows/blob/main/docs/evidence/reproducible-build-2026-09-13.json)에
두 도구 사슬과 해시 셋이 적혀 있습니다.

그래서 일치하면 강한 증거입니다. 일치하지 않으면 더 살펴볼 이유이지, 변조의 증거는 아닙니다.

- **재현 가능한 빌드 이전의 태그.** v0.5.0부터 여덟 개 릴리스가 모두 여기에 해당합니다. 태그의 소스에
  `build/normalize_pe.py`가 없다면 그 실행 파일에는 빌드 시각과 무작위 GUID가 찍혀 있으므로, 다시
  빌드해도 일치하지 않습니다.
- **다른 컴파일러 빌드.** 직접 빌드할 때 출력된 `compiler` 줄을, 로그가 보관되어 있는 동안 릴리스
  실행 로그의 것과 비교하세요. v0.6.26 이후의 릴리스라면 Rust 도구 모음(실행이 출력하는 `rustc -Vv`)과 MSVC 링커도
  비교하세요.
- **다른 Python이나 zlib 빌드.** 두 압축 파일 안의 파일이 모두 같은데(아래 비교가 아무것도 출력하지
  않는데) 압축 파일의 다이제스트가 다르다면, 차이는 압축 파일을 쓰는 방식에 있고 압축기를 가리킵니다.
  그 태그의 계열 Python(v0.6.19-beta.3부터는 3.14, 그보다 앞선 태그는 3.13)으로 빌드했는지, 그 Python이
  어떤 zlib를 출력하는지 확인하세요.
- **어떤 파일이 다른지.** 아래 코드는 두 압축 파일을 풀지 않은 채 안의 파일들을 비교합니다. clone한
  폴더에서, `$published`를 내려받은 파일을 저장한 위치로 바꿔 실행하세요. 모든 파일이 같으면 아무것도
  출력하지 않고, 그렇지 않으면 다른 파일을 어느 쪽에서 왔는지와 함께 나열합니다. 내용이 다른 파일은
  양쪽 압축 파일에서 한 번씩 나오고, 한쪽 압축 파일에만 있는 파일은 한 번 나옵니다.

  ```powershell
  function Get-ZipDigests([string]$Zip) {
      Add-Type -AssemblyName System.IO.Compression.FileSystem
      $archive = [IO.Compression.ZipFile]::OpenRead((Resolve-Path $Zip))
      try {
          foreach ($entry in $archive.Entries) {
              $stream = $entry.Open()
              try { $digest = (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash }
              finally { $stream.Dispose() }
              [pscustomobject]@{ Name = $entry.FullName; SHA256 = $digest }
          }
      } finally { $archive.Dispose() }
  }
  $published = "$HOME\Downloads\CodexAutoResume-vX.Y.Z-win-x64.zip"   # 내려받은 파일을 저장한 곳
  Compare-Object (Get-ZipDigests $published) `
                 (Get-ZipDigests .\build\dist\CodexAutoResume-vX.Y.Z-win-x64.zip) -Property Name, SHA256
  ```

  재현 가능하게 빌드된 태그라면 압축 파일 안의 Python, PowerShell, 배치, 데이터 파일은 체크아웃한 소스에서
  그대로 복사된 것이므로, 그중 하나라도 다르다면 이슈로 알려 주실 만합니다.

## 코드 서명

이 프로젝트가 빌드하는 것에는 Authenticode 서명이 없습니다. 프로그램도, 설치 마법사도, `Install.cmd`와
`Uninstall.cmd`도, PowerShell 스크립트도 서명되어 있지 않습니다. v0.6.26 이후의 압축 파일에는 Python 인터프리터가
없으므로 다른 누가 서명한 파일도 없습니다. v0.6.26까지는 함께 들어 있던 인터프리터 - python.org embeddable 런타임의
`pythonw.exe`, `python.exe`와 그 DLL - 에 배포될 때의 서명이 그대로 있었습니다. Python Software Foundation의 서명이고,
Visual C++ 런타임 DLL 두 개(`vcruntime140.dll`과 `vcruntime140_1.dll`)에는 Microsoft의 서명입니다.

- **로그인할 때 시작되는 프로세스는 서명되어 있지 않습니다.** 로그인 시 시작이 켜져 있다면 Windows는 워처 호스트
  `app\bin\CodexAutoResume.exe`를 시작하고, 그것이 `car_core.dll`을 불러옵니다. v0.6.26까지는 이 프로젝트의 서명 없는
  Python 코드를 실행하는, 서명된 번들 `pythonw.exe`였습니다.
- **`runtime\python.exe`와 `runtime\pythonw.exe`는 v0.6.26 이후로 Python이 아닙니다.** Rust 작업 공간에서 빌드한 이
  프로젝트의 작은 프로그램 car-legacy이며, 예전 버전이 남긴 것 - 부트스트랩, 로그인 값, 알림 단추, 예전 Codex 플러그인
  사본의 스킬이나 MCP 런처 - 때문에 그 이름으로 남아 있습니다. 공개된 버전이 쓴 명령줄만 `app\bin\codex-auto-resume.exe`나
  워처 호스트에 넘겨 실행하고, 다른 줄은 아무것도 실행하지 않은 채 모두 거절합니다.
- **서명되지 않은 것:** 설정 창 `CodexAutoResumeSettings.exe`, 워처 호스트 `CodexAutoResume.exe`, `app\bin`의 Rust
  프로그램(`codex-auto-resume.exe`, `codex-auto-resume-setup.exe`, `codex-auto-resume-link.exe`)과 `car_core.dll`,
  `runtime\`의 두 대역 프로그램, Codex가 플러그인의 도구와 패널을 위해
  시작하는 MCP 런처 `codex-auto-resume-mcp.exe`, 설치 마법사 `CodexAutoResume-Setup-vX.Y.Z.exe`와
  `CodexAutoResume-Advanced-Setup-vX.Y.Z.exe`, `Install.cmd`와 `Uninstall.cmd`, 그리고 이 프로젝트의 스크립트들입니다. `.cmd` 파일은 애초에 Authenticode 서명을 담을 수 없습니다.
- v0.6.0부터는 실행 파일에 - v0.6.26 이후로는 Rust 프로그램과 `car_core.dll`에도 - 버전 리소스가 있어서 **Properties → Details**(한국어 Windows에서는
  속성 → 자세히)에 제품 이름, 버전, 그리고 작성자 이름이 적힌 저작권 줄이 보입니다. 이것은 v0.6.0에
  들어 있고, v0.5.0부터 v0.5.7까지의 실행 파일은 그 제품 정보 없이
  빌드되었습니다. 이것은 파일 안의 텍스트일 뿐 서명이 아닙니다. 누구나 쓸 수 있고,
  Windows의 보안 알림은 여전히 게시자를 알 수 없다고 표시합니다.

그 때문에 보게 될 수 있는 것은 이렇습니다.

- **SmartScreen, 수동 경로에서.** 내려받은 ZIP을 탐색기로 풀면 다운로드에 붙은 웹 표시(mark of the
  web)가 풀려 나온 파일에도 옮겨지므로, `Install.cmd`를 실행할 때 게시자를 알 수 없다는
  *Windows protected your PC* 창(한국어 Windows에서는 "Windows의 PC 보호")이 뜰 수 있습니다. 이 경고는
  파일이 서명되지 않았고 널리 보이는 파일이 아니라는 뜻이지, 어떤 검사에 실패했다는 뜻이 아닙니다. 그것이
  공개된 파일임을 알려 주는 것은 위의 다이제스트 확인입니다.
- **SmartScreen, 설치 마법사에서.** 내려받은 설치 마법사를 실행할 때도 같은 *Windows protected your PC* 창이 뜰
  수 있으며, **추가 정보**를 누른 뒤 **실행**을 누르면 시작됩니다. 묻는 것은 설치 마법사 하나뿐입니다. 설치
  마법사가 푼 것에는 웹 표시가 없으므로, 그 안의 `Install.cmd`는 다시 묻지 않습니다.
- **스마트 앱 컨트롤(Smart App Control).** 켜져 있는 PC에서는 서명되지 않은 프로그램과 스크립트를
  차단할 수 있고, 파일 하나만 예외로 두는 방법은 없습니다. v0.6.26 이후로는 워처 자신의 프로세스인 워처
  호스트도 거기 들어갑니다. 차단은 그 대상이 된 것에 적용됩니다 - 예를 들어 설치 마법사, 워처 호스트, 설정 창, 플러그인의 도구와 패널, `Install.cmd`,
  설치 프로그램의 PowerShell 스크립트, 또는 시작 메뉴 바로 가기를 만들려고 설치 단계가 PowerShell로
  컴파일하는 C# 코드. 이 목록을 스마트 앱 컨트롤로 시험해 보지는 않았습니다. 이 프로젝트는 스마트 앱
  컨트롤을 끄라고 요청하지 않습니다.

둘 중 하나에 막혔다면 파일 이름과 메시지를 적어 이슈를 열어 주세요.

## 확인되지 않은 것

- **v0.6.6의 압축 파일 이름을 가진 릴리스가 둘 더 있습니다.**
  [`v0.6.6-alpha`](https://github.com/songyb111-gachon/codex-auto-resume-windows/releases/tag/v0.6.6-alpha)는
  v0.6.6을 처음 잘랐다가 접어 둔 후보이고,
  [`v0.6.6-beta`](https://github.com/songyb111-gachon/codex-auto-resume-windows/releases/tag/v0.6.6-beta)는
  패널이 자기 테마를 갖기 전에 v0.6.6으로 처음 발표된 빌드입니다. 둘 다 지우지 않고 남겨 두었습니다. 태그
  이름을 바꾸어도 이미 붙어 있던 파일의 이름은 바뀌지 않으므로, 두 압축 파일의 이름도
  `CodexAutoResume-v0.6.6-win-x64.zip`입니다. 이름은 같고 바이트도 다이제스트도 다릅니다. 3단계는
  `scripts/release.json`에 `0.6.6`으로 고정된 값과 견주는데, 그것은 접미사 없는 태그 `v0.6.6`에 공개된
  릴리스의 값이지 둘 중 어느 쪽의 값도 아닙니다. 그래서 어느 사전 릴리스의 페이지에서 받은 파일이든 비교에서
  어긋나며, 그것이 비교가 제 일을 하는 모습입니다. 무엇도 그것들을 가져가지 않습니다. 업데이트 확인은 `releases/latest`가 끝나는 URL에서 태그를 읽어
  `vMAJOR.MINOR.PATCH`만 받아들이고, v0.6.11부터 제안할 수 있는 사전 릴리스는 설치된 버전과 최신
  릴리스보다 모두 새로워야 하는데, 이 둘은 결코 그렇지 않습니다.

- **릴리스는 GitHub의 immutable release가 아닙니다.** GitHub는 v0.5.0부터 v0.6.0까지의 릴리스를 모두
  immutable이 아니라고 표시합니다. v0.6.0도 공개한 뒤에 API에 직접 물어보았고 마찬가지였으며, 2026-10-22에 물어본 v0.6.17도 마찬가지입니다. immutable release는 공개된 릴리스의 파일을 바꾸거나 태그를 옮기는
  것을 GitHub 자체가 거부하게 하는 저장소 설정입니다. 릴리스 워크플로는 v0.5.4부터 이미 asset이 있는
  버전 위에 다시 공개하는 것을 거부합니다. 그 워크플로의 v0.5.2와 v0.5.3 버전은 반대였습니다. 태그를
  지정한 수동 실행이 그 태그를 다시 빌드해 릴리스의 asset을 교체했고(`--clobber`), 그 워크플로 사본은
  지금도 그 태그에 남아 있습니다. 어느 쪽이든 그것은 워크플로의 규칙일 뿐 저장소에 쓰기 권한이 있는
  모든 사람을 막지는 않습니다. 그런 사람은 asset을 손으로 바꾸거나, 그 예전 사본 중 하나를 그것을 담은
  브랜치에서 실행할 수 있습니다(자기 태그에서 수동 실행하면, 이미 있는 릴리스를 만들려고 할 때 멈춥니다). 바뀐 압축 파일을 드러내 주는 것은 `main`에 고정된 다이제스트, 그리고 4단계처럼 릴리스
  워크플로와 태그를 지정해 확인한 attestation이고, 위의 절차가 둘 다 쓰는 이유가 그것입니다.
- **v0.5.7까지의 압축 파일은 예전 릴리스 워크플로에서 나왔습니다.** v0.6.0 전에 공개된 모든
  압축 파일은 action을 고정된 커밋이 아니라 움직이는 태그로 참조하는 단일 작업(job)이 빌드했고, 그
  실행 파일은 재현할 수 없습니다. v0.6.0은 빌드와 공개를 나눈 워크플로가 만든 첫 압축 파일이고,
  모든 action이 전체 커밋으로 고정되어 있으며, 태그를 다시 빌드해 실행 파일을 맞춰 볼 수 있는 첫
  릴리스이기도 합니다. 그것은 릴리스 하나이지 기록이 아닙니다. 이 문서의 나머지는 읽는 사람이 스스로
  확인할 수 있는 것에 관한 것이고, v0.5.0부터 v0.5.7까지에 대한 답은 여전히 해시와 릴리스 페이지,
  그리고 v0.5.4부터는 attestation입니다.
- **태그는 서명되어 있지 않습니다.** `vX.Y.Z`를 clone한다는 것은 그 태그가 여전히 원래 자리를
  가리킨다고 믿는다는 뜻입니다. 태그 push로 공개된 압축 파일이라면 attestation은 실제로 빌드된 커밋을
  기록하고, 다시 빌드할 때 `git rev-parse HEAD`를 출력하는 이유가 그것입니다. v0.5.0부터 여덟 개
  릴리스의 압축 파일을 모두 빌드한 예전의 단일 작업 워크플로는, 태그에 대해 수동으로 실행해
  `plugin.json`에 그 버전이 적힌 다른 ref를 빌드한 경우에도 공개할 수 있었습니다. 어떤 이벤트가 그
  실행을 시작했는지는 attestation에 기록됩니다.
- **새 릴리스에는 한동안 고정값이 없습니다.** 고정값은 공개된 뒤에 커밋됩니다. 그 전까지, 그리고 그
  전에 가져온 플러그인 사본에서는, 플러그인 경로가 공개된 `.sha256`으로 대신 확인하고 그렇다고
  알립니다. 설치가 등록한 플러그인 사본은 압축 파일의 `release.json`을 가지고 있고, 그것은 자기 버전의
  다이제스트를 담을 수 없습니다. 그래서 `main`에 고정값이 생긴 뒤에도, 그 사본을 통한 `-Force` 실행은
  `.sha256`으로 대신 확인하고 `-ArchivePath` 실행은 아무것과도 대조하지 않으며, 각각 그렇다고 알립니다.
- **기기 사이의 재현성.** 위에 적은 대로이며, v0.5.0부터 여덟 개 릴리스는 어느 것도 공개된 바이트
  그대로 다시 빌드할 수 없습니다.
- **`Install.cmd`는 압축 파일을 확인하지 않고**, **플러그인 경로는 attestation을 확인하지 않습니다.**
- **v0.5.4보다 앞선 압축 파일에는 attestation이 없습니다.**
- **고급판 압축 파일은 v0.6.11부터 고정됩니다.** `scripts/release.json`의 `advanced` 안 `sha256` 표는
  고급판을 공개하는 첫 릴리스인 v0.6.11에서 시작합니다. 그보다 먼저 고급판을 실어 나른 사전 릴리스 넷, v0.6.11-alpha, v0.6.11-beta, v0.6.11-beta.2, v0.6.11-beta.3은
  고정되지 않으며, 그런 고급판 압축 파일에는 `.sha256`과 attestation이 있고, 플러그인 경로는 `.sha256`으로 대신
  확인하며 그렇다고 알립니다.
- **제안된 액션 업그레이드 넷이 모두 들어갔고, 그중 둘은 아무것도 시험해 볼 수 없습니다.** Dependabot이
  `actions/checkout`을 v7.0.1로, `actions/setup-python`을 v7.0.0으로(그 뒤 v7.1.0으로 더 올랐습니다),
  `actions/attest-build-provenance`를 v4.2.2로, 산출물 한 쌍(그 뒤 `upload-artifact` v7.0.2와
  `download-artifact` v8.0.2로 더 올랐습니다)을 올리는 풀 리퀘스트를 열었습니다. 넷 다 전체 커밋 고정과 버전 주석을
  지키며, 어느 것도 공개된 보안 수정이 아닙니다.

  v0.6.0을 공개하고 확인한 뒤에 들어갔고, `checkout`과
  `setup-python`이 먼저였습니다. 새 다이제스트는 모두 상위 저장소의 git ref에서 직접 풀어낸 뒤에
  적었고, 교체되는 다이제스트도 같은 때에 다시 풀어 보아 조용히 다른 곳을 가리키게 된 것이 없는지
  확인했습니다. 각각 한 줄인 변경으로 넣었습니다. 제안된 풀 리퀘스트는 워크플로 파일을 통째로 LF에서
  CRLF로 다시 쓰기도 했는데, `.gitattributes`는 바로 그것을 막으려고 있습니다.

  `checkout`과 `setup-python`은 `test.yml`이 푸시마다 돌리므로 CI가 진짜 확인이 되고, 통과했습니다.
  나머지 셋은 아닙니다. `download-artifact`와 증명 액션은 공개 작업에서만 도는데 CI도
  `workflow_dispatch`도 그 작업에 들어가지 않고, `upload-artifact`는 디스패치에서 돌지만 그 짝은
  돌지 않습니다. 그 뒤의 모든 릴리스가 그 절반을 돌렸으므로 실제 태그 푸시가 그것을 증명했습니다.

  그래도 무모하지 않은 이유는 실패가 어디에 떨어지는지에 있습니다. 두 단계 모두 `gh release create`
  *앞*에서 돕니다. 내려받아지지 않는 산출물이나 서명되지 않는 증명은 아무것도 공개하지 않은 채 실행을
  실패시킵니다. v0.6.0의 첫 태그 푸시가 다른 이유로 정확히 그렇게 실패했습니다. 반쯤 만들어지는 것은
  없고, 불변 규칙은 아예 걸리지 않으며, 고치는 방법은 태그를 옮기는 것이지 버전을 태우는 것이 아닙니다.

  `attest-build-provenance` v4에 대한 우려 하나는 확인해 보았고, 확인을 견디지 못했습니다. 상위
  저장소는 v4를 `actions/attest`를 감싼 껍데기라고 설명하는데, 그러면 고정 테스트가 볼 수 없는 층이
  새로 생긴 것처럼 들립니다. 두 `action.yml`을 읽어 보면 그렇지 않습니다. 이것이 대체하는 v2.4.0은 이미
  내부 액션 둘을 부르는 composite이고, v4.2.2는 하나를 부릅니다. 둘 다 부르는 것을 전체 커밋으로
  고정합니다. 간접 층은 새로 생긴 것이 아니고, v4 쪽이 더 적습니다.

검증은 그 파일이 이 프로젝트가 공개한 파일이라는 것을 알려 줍니다. 코드가 안전하다는 것까지 알려
주지는 않습니다. 코드가 무엇을 할 수 있고 그것이 어떻게 강제되는지는
[SECURITY.md](SECURITY.md)를 보세요.
