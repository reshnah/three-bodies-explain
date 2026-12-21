# 삼체(三体 Three-body) 중국어 해설 플레이어

모바일/태블릿/PC에서 유튜브 영상과 실시간 AI 중국어 해설(원문·병음·한국어 번역·어휘/문법 노트)을 동기화해서 시청할 수 있는 정적 웹 플레이어입니다.

## 바로 보기 (GitHub Pages)
* https://reshnah.github.io/three-bodies-explain/

## 포함 파일
* `index.html` — 모바일 최적화 유튜브 IFrame + 실시간 해설 동기화 플레이어
* `notes.json` — 《三体 Three-body》 제1화 전체 해설 데이터 (347문장, 277개 핵심 노트)
* `generate_notes.py` — YouTube 오디오 + 타임스탬프 기반 해설 생성 스크립트 (Gemini API)
* `start_server.py` / `start.bat` — 로컬 Wi-Fi 시청용 HTTP 서버

## 주요 기능
* 상단 고정 유튜브 플레이어 + 하단 자동 스크롤/하이라이트 해설 카드
* 카드 터치 시 즉시 해당 시간으로 이동 및 재생
* 이전/다음 대사, `-3s`, 현재 문장 다시 듣기(`↻`), **현재 문장 반복(`🔁`)**, 배속(`0.7x`~`1.5x`)
* 병음 / 한국어 / 해설 개별 ON·OFF, **번역 가림 모드**(터치 시 공개)
* 실시간 검색, 북마크(`⭐`), 마지막 시청 위치 자동 저장(`localStorage`)
