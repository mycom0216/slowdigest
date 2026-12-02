# SlowDigest

MySQL / PostgreSQL 슬로우쿼리 로그를 **쿼리 지문(fingerprint)별로 집계**하는 CLI. 외부 의존성 없음(Python 3.10+ 표준 라이브러리).

리터럴만 다른 쿼리를 하나로 묶어서, 개별 최대 시간이 아니라 **유형별 총 시간·건수**로 튜닝 우선순위를 보여 줍니다.

## 실행
```bash
cd slowdigest
set PYTHONPATH=src            # PowerShell: $env:PYTHONPATH="src"
python -m slowdigest summarize samples/mysql_slow.log --top 5
python -m slowdigest summarize samples/pg.log --top 5 --sort max --format json
python -m unittest discover -s tests
python samples/make_samples.py   # 합성 샘플 재생성 (고정 시드)
```

| 옵션 | 설명 |
|---|---|
| `--top N` | 상위 N개 지문 (기본 10) |
| `--format md|json` | 출력 형식 (기본 md) |
| `--sort total|max|count|avg` | 정렬 기준 (기본 total) |
| `--dialect auto|mysql|pg` | 형식 강제 (기본 auto 감지) |

종료 코드: 0 정상, 2 입력 오류(파일 없음, 알 수 없는 형식).

## 구조
```
src/slowdigest/  parser · fingerprint · aggregate · report · cli
samples/         mysql_slow.log, pg.log (합성 데이터), make_samples.py (고정 시드 생성기)
tests/           unittest 20개
docs/            요구사항 분석서·명세서, 개발일정표, 포트폴리오, 순서도, 데이터 정의서
```

## 동작
파싱 → 정규화(주석 제거, 문자열·숫자·`$n`을 `?`로, `IN (...)`은 `in (?+)`) → SHA-1 앞 8자로 지문 ID → 지문별 건수·총/평균/최대 시간·최대 rows_examined·가장 느린 실행(대표 예시) 집계 → 정렬·상위 N → 마크다운/JSON.

## 검증 현황 (합성 샘플, 1회 측정)
| 샘플 | 쿼리 | 지문 | 처리 시간 |
|---|---|---|---|
| mysql_slow.log (953줄) | 190 | 5 | 3.5ms |
| pg.log (365줄) | 200 | 4 | 3.2ms |

단위 테스트 20개 통과. 합성 데이터 기준이므로 회귀 방지용 수치이고, 실제 서비스 성능을 뜻하지 않습니다.

## 주의
- **대표 예시에는 쿼리 원문이 그대로 들어갑니다.** 지문에는 리터럴이 남지 않지만 대표 예시에는 이메일 같은 값이 있을 수 있으니, 공유 전에 확인하세요.
- 정규식 기반입니다. MySQL `\'` 이스케이프, PostgreSQL `$$` 인용 문자열, 라인 주석 안의 따옴표는 처리하지 못합니다.
- PostgreSQL은 `duration:`과 `statement:`가 한 줄에 있는 형식만 지원합니다. `csvlog`/`jsonlog`는 미지원입니다.
- 파일 전체를 메모리에 읽고, 시간대는 해석하지 않습니다.

문서는 [docs/](docs/) 참고.
