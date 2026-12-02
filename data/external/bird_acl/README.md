# BIRD-ACL (financial 부분)

출처: https://github.com/klisura-code/LLM-Access-Control-Datasets (MIT). Klisura et al., "Role-Conditioned Refusals", Findings of EACL 2026. 2026-11-15 반입.

- `LLM-Access-Control-Datasets-main.zip`: 저장소 원본 (BIRD-ACL 35,856건, Spider-ACL 포함).
- `bird_acl_financial.jsonl`: BIRD-ACL 중 `db_id == "financial"` 280건. 질문 70개 x 역할 4개. `policy_sql`과 `schema_ddl`은 모든 행에서 같아 아래 두 파일로 분리했다.
- `financial_policy.sql`: 네 역할의 GRANT 문.
- `financial_schema_ddl.sql`: PostgreSQL 스키마.

역할 (테이블·열 단위 허용/거부, 상세도 등급 없음)
- User_1: 8개 테이블 전부
- User_2: account, disp, district, order 테이블만
- User_3: 8개 테이블, 식별자와 일부 열만
- User_4: account, disp, district, order의 일부 열만

판정 분포: User_1 PERMIT 70 / User_2 PERMIT 18, DENY 52 / User_3 PERMIT 8, DENY 62 / User_4 PERMIT 3, DENY 67.

BIRD dev financial 106문항과의 관계: 70문항이 겹치고(question_id 동일), 36문항은 BIRD-ACL에 없다.
