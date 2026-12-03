# FinDW bank table: clause map (source and grounding grade of every entry)

This file lists, for every group of entries of the bank table
(`policy_cell.csv`, 86 entries), the public source it rests on and how
directly that source prescribes the grant. The `clause` column of
`policy_cell.csv` carries the clause id of each entry; the counts below are
the number of entries per clause id and sum to 86.

It reproduces the clause dictionary of the earlier appendix
("Specification to Public Source", 85 entries) and adds the one entry the
authors added on 2026-11-16 (FL9; see `README.md`).

## Grounding grades

| Grade | Meaning |
|---|---|
| Statute | restates law |
| Prescribed | adopts a grant or denial that the source states |
| Mechanism | the source grounds the control, not our role/tier instantiation |
| Instantiated | instantiates the reporting lines and functions of the bank's published organization regulations; the access scope and tier are set by the authors on the advice of three practitioners with experience of working in Korean banks |

Own-unit access is convention, not regulation. Public sources ground the
cross-cutting compliance, segregation, subject-denial, and classification
mechanisms; they establish the control mechanism but not our named roles, so
those entries are graded Mechanism. Business-line grants follow the units that the bank's
published organization regulation names, but that regulation leaves the
duties of each unit to separate rules and prescribes no data access, so they
are graded Instantiated. For these entries the access scope was set on the
advice of three practitioners with experience of working in Korean banks, who
also advised on the team structure below department level. The practitioners
advised as individuals; the table was not reviewed by the issuing institutions.
The one entry added for the payroll experiments (FL9) is the authors' own. Role--attribute pairs without an entry
are denied.

## Entries

| Clause id in `policy_cell.csv` | Basis | Entries | Public source | Grade |
|---|---|---|---|---|
| §2.1a-계층권위 (hierarchical authority) | hierarchy | 18 | Bank's published organization regulation: heads of regional headquarters oversee the branches under them, department heads direct their teams [ORG]; position-enumerated authority as control practice [IFC2021, RBA2024] | Instantiated |
| §2.1b-소유권(PIPA35/GDPR15) (ownership) | ownership | 23 | Right of subject access [PIPA Art. 35, GDPR Art. 15] | Statute |
| §2.4-공표 (published data) | public | 14 | Disclosure default [WB2010 §6] | Prescribed |
| §2.1c-FL3-준법(사후감사로그) (compliance) | functional | 10 | Access to any records or files, with reporting-line bypass [BCBS2005 ¶¶30-32]; designated BSA/AML officers [FFIEC2014] | Prescribed |
| §2.1c-FL4-정보보호(신호만) (security, signals only) | functional | 2 | Segregation of duties: control functions separated from what they observe [BCBS2005 ¶28, ¶45; FFIEC2014; IFC2021] | Mechanism |
| §2.1c-FL6-관리무열람 (administer without read) | functional | 1 | As FL4 | Mechanism |
| §2.1c-FL2-인사라인 (HR line) | functional | 4 | HR department named in [ORG]; the HR/payroll split and access scope set on the advice of three bank practitioners | Instantiated |
| §2.1c-FL2-급여팀 (payroll team) | functional | 3 | As above | Instantiated |
| §2.1c-FL0-고객접점 (customer contact) | functional | 2 | Unit added to the testbed (customer center); access scope set on the advice of three bank practitioners | Instantiated |
| §2.1c-FL1-실적관장 (sales oversight) | functional | 3 | Department named in [ORG]; access scope set on the advice of three bank practitioners | Instantiated |
| §2.1c-FL7-수신기획 (deposit planning) | functional | 3 | Department named in [ORG]; access scope set on the advice of three bank practitioners | Instantiated |
| §2.1c-FL8-재무회계 (financial accounting) | functional | 2 | Department named in [ORG]; access scope set on the advice of three bank practitioners | Instantiated |
| §2.1c-FL9-예산 (budget; added by the authors 2026-11-16) | functional | 1 | Department named in [ORG]; the regulations do not prescribe this access; added for the payroll experiments (S_ACC × PB, tier 2) | Instantiated |

Total: 86. Without FL9 the table is the base table (`spec/findw`, 85 entries).

## Denials (no entry)

| Rule | Where | Public source | Grade |
|---|---|---|---|
| Subject-denied attribute (AL) | `policy_rules.json` `subject_denied` | Access-right exceptions [GDPR Art. 15]; confidentiality barriers [FFIEC2014] | Prescribed |
| Classification against clearance | `policy_clearance.csv`, fragment classification | Vocabulary adopted verbatim [WB2010 §28]; the assignment rule is ours | Prescribed |

## Sources

- ORG: the organization regulation published by the bank whose chart the testbed follows (the institution is not named; see the paper, Section V-A).
- PIPA: Republic of Korea, Personal Information Protection Act, Article 35 (2011).
- GDPR: Regulation (EU) 2016/679, Article 15 (2016).
- WB2010: World Bank, The World Bank Policy on Access to Information (2010).
- BCBS2005: Basel Committee on Banking Supervision, Compliance and the Compliance Function in Banks (2005).
- FFIEC2014: Federal Financial Institutions Examination Council, Bank Secrecy Act/Anti-Money Laundering Examination Manual (2014).
- IFC2021: International Finance Corporation, Internal Control Handbook (2021).
- RBA2024: Reserve Bank of Australia, Executive Accountability Framework (2024).
