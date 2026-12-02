# BIRD financial (dev)

출처: BIRD dev 세트 `dev_20240627` (https://bird-bench.github.io, dev.zip). 2026-11-15 반입.

- `bird_financial_dev.json`: `dev.json`(1,534문항) 중 `db_id == "financial"` 106문항. 필드: question_id, db_id, question, evidence, SQL, difficulty. 난이도 simple 62, moderate 37, challenging 7.
- `bird_financial_tables.json`: `dev_tables.json`의 financial 항목.
- 원본 DB는 `data/raw/bird_financial/financial.sqlite` (테이블 8개, trans 1,056,320행). 재배포하지 않는다.

확인: 정답 SQL 106개가 모두 이 DB에서 오류 없이 실행됨.

해시(sha256)
- dev.json 원본: 630272f2b1c44d8cef2c3b246f623355cf0bbc1e832c81061df895530dfc2f06
- financial.sqlite: d15d89cdb068a202b6f2b99342af44dffc1d52545b39ceaf62efdc0ba570101e
