# 인하의 다음 배움 — CTL 제안광장

기존 Flask 프로젝트 교체판입니다. 그림 생성·AI 키·행사 코드 없이 작동합니다. HTML 단독, GitHub Pages 단독에서는 게시판 API가 실행되지 않습니다.

## 기존 배포에 적용

1. 기존 저장소 루트의 `app.py`, `test_app.py`, `README.md`와 `site/index.html`을 교체합니다. 기존 `Dockerfile`, `requirements.txt`, `.github/workflows/test.yml`은 그대로 둡니다.
2. 호스팅에서 기존 저장소를 재배포합니다. 영구 볼륨 `/data`와 쓰기 권한(컨테이너 UID 10001)을 유지합니다. API 키는 이 버전에서 읽지 않습니다. 기존 키가 이 앱에만 쓰였으면 호스팅 설정에서 제거해도 됩니다.
3. 배포한 HTTPS 주소에서 제안을 올려 봅니다. 기존 이미지 및 제안 데이터는 자동으로 변환하거나 삭제하지 않습니다. 이 버전은 DB에 신규 게시판 테이블을 생성합니다. 기존 데이터는 관리자 검토 후 필요하면 직접 옮기세요.

## 공개 방식과 관리

- 기본값: 제안·댓글은 운영진 승인 후 공개. 서버 콘솔에서 `flask --app app queue`를 실행합니다. 예: `flask --app app moderate post 1 public`, `flask --app app moderate comment 3 public`. 공개 글을 내리려면 마지막 인자를 `hidden`으로 바꿉니다.
- 발표에서 즉시 반영을 보여주고 싶다면 호스팅 환경 변수 `CTL_AUTO_PUBLISH=1`로 설정 후 재배포합니다. 설정 이전 대기 글은 따로 승인해야 합니다. 공개 노출이 길어지면 수동 검토 모드를 권장합니다.
- 욕설·일부 연락처·링크 차단은 기본 필터이며, 문맥 판단·모든 개인정보 또는 모든 변형 표현을 보장하지 않습니다. 로그인 없는 브라우저 쿠키를 사용하므로 좋아요·투표는 브라우저 단위이고 닉네임은 인증되지 않습니다. 일반 투표는 다른 보기를 누르면 변경됩니다. 공개 서버에서는 호스팅의 요청 속도 제한을 함께 켜세요.
- `site/inha-logo.png`에 사용 승인을 받은 인하대 공식 PNG 원본을 추가하면 상단에 표시됩니다. 없으면 학교명 텍스트만 표시됩니다. 제공된 디자인은 공식 사이트를 모방하지 않는 프로젝트 시안입니다.

## 로컬 점검 (macOS/Linux)

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v
CTL_DB="$PWD/board.sqlite" CTL_SECURE_COOKIE=0 CTL_AUTO_PUBLISH=1 flask --app app run --port 8000
```

HTTPS 서버에서는 `CTL_SECURE_COOKIE=0`을 설정하지 않습니다. Python/SQLite의 `RETURNING`을 사용합니다(Dockerfile의 Python 3.12 기준).

## 공지와 질문 안내

공지는 공식 CTL 홈페이지의 상세 게시글 링크를 수집합니다. 실패하면 공식 링크를 안내합니다. 질문 탭은 확인된 공식 소개에 대한 안내와 최근 공지 제목 검색을 제공하며 생성형 AI가 아닙니다. 질문 원문은 공식 사이트에 전송하지 않으며 앱 DB에도 저장하지 않습니다. 일정·조건은 공지 원문에서 확인하도록 안내합니다.
