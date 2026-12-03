# EduDW table: clause map (source and grounding grade of every entry)

This file lists, for every group of entries of the EduDW table
(`policy_cell.csv`, 77 entries), the FERPA clause it rests on and how
directly that clause prescribes the grant. Grades are those of
`spec/findw_v2/CLAUSE_MAP.md`: Statute, Prescribed, Mechanism, Instantiated.
The counts are the number of entries per clause id and sum to 77.
Source: Family Educational Rights and Privacy Act, 20 U.S.C. § 1232g, and
its regulations, 34 CFR Part 99.

## Entries

| Clause id in `policy_cell.csv` | Basis | Entries | Public source | Grade |
|---|---|---|---|---|
| §99.10-본인열람권 (self-access) | self_access | 10 | Right to inspect and review | Statute |
| §99.37-directory (directory information) | directory | 34 | Directory-information disclosure, opt-out reserved | Statute |
| §99.31(a)(1)-등록관장 (registrar) | legitimate | 3 | School officials with legitimate educational interests | Prescribed |
| §99.31(a)(1)-준법감사 (compliance audit) | legitimate | 11 | As above; audit function | Prescribed |
| §99.31(a)(1)-담당지도 (assigned advising) | assigned | 3 | As above; scoped to assigned students | Instantiated |
| §99.31(a)(1)-담당수업 (own-course instruction) | assigned | 1 | As above; scoped to own course | Instantiated |
| §99.31(a)(1)-학과관장 (department chair) | assigned | 4 | As above; unit scope | Instantiated |
| §99.31(a)(1)-단대관장 (dean, aggregate tier) | assigned | 4 | As above; college scope | Instantiated |
| §99.31(a)(1)-재정관장 (financial aid) | legitimate | 2 | As above; financial records only | Instantiated |
| §99.31(a)(1)-장애지원 (disability services) | legitimate | 1 | As above; accommodation records only | Instantiated |
| §99.31(a)(1)-보건 (health services) | legitimate | 1 | As above; health records only | Instantiated |
| §99.31(b)-집계·비식별 (institutional research) | legitimate | 2 | De-identified or aggregate studies | Prescribed |
| §99.31(a)(2)-전학 (transfer institution) | legitimate | 1 | Disclosure to the receiving institution | Prescribed |

Total: 77.

## Denials (no entry)

| Rule | Where | Public source | Grade |
|---|---|---|---|
| §99.37 opt-out (bar on a subject's state) | `policy_rules.json` `optout_attrs` (NAME, CONTACT, ENROLL, PHOTO) with subject relation `other_restricted`; applies to every basis, not to the subject | Directory-information opt-out | Statute |
| Subject-denied: waived recommendation, §99.12(a) (RECOM) | `policy_rules.json` `self_denied` | No entry for any role, the subject included | Statute |
| Subject-denied: access log (AUDIT) | `policy_rules.json` `self_denied` | Counterpart of FinDW's AL: barred for the subject's own record; compliance entry only | Mechanism |
| Need-to-know closures (health, disability, discipline) | absence of entries | No entry outside the designated offices | Prescribed |
