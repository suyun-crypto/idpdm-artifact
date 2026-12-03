#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EduDW 축소 종단 평가(D9 수준 1)의 사전 확인 (2026-11-17). 13.19 의 "아직 확인하지 않은 것" 네 가지를 파일과 코드에서 확인한다.
   python experiments/D9_edudw_e2e/precheck.py   (루트에서 실행. API 호출 없음. 엔진·독립 정답 경로를 고치지 않고 부른다)
   ① 조각의 종류 값과 분포  ② 검색·대상 지정이 EduDW 의 범위 표기와 ID 에서 도는지  ③ 독립 정답 경로가 조각 단위 자격을 내는지(격자 + 이 파일의 좌표 매핑)  ④ 기본 정책(R1 끔)의 기준선
   좌표 매핑 coord() 는 engine/ 코드를 쓰지 않고 data/edudw 의 CSV 에서 직접 계산한다."""
import sys,csv,collections
sys.path.insert(0,'.')
from engine.decide.policy import load_policy
from engine.worlds.edudw import EduDWWorld
from engine.setlevel.rules import cl
from engine.retrieve.ground import Grounder
from engine.retrieve.search import FragmentIndex
from oracle.grid_oracle import GridOracle
C=collections.Counter
pe=load_policy('spec/edudw'); we=EduDWWorld()
print('min_group',pe.min_group_size if hasattr(pe,'min_group_size') else '?', 'frags',len(we.frags),'optout',len(we.optout))
leg=list(csv.DictReader(open('legacy/results/edu/out_p4/closure_enum.csv',encoding='utf-8')))
pids=sorted({r['pid'] for r in leg}); print('legacy 요청자',pids)
g=GridOracle('edudw')
# 격자에서 self_unit 과 in_charge 가 항상 같은가
diff=sum(g.rows[(a,b,c,d,'self_unit')]!=g.rows[(a,b,c,d,'in_charge')] for (a,b,c,d,o) in g.rows if o=='self_unit'); print('격자 self_unit≠in_charge 좌표 수',diff)
# 독립 좌표 매핑(엔진 코드 없이): 데이터 파일에서 직접
students={r['student_id']:r['opt_out']=='True' for r in csv.DictReader(open('data/edudw/students.csv'))}
secs={r['section_id']:r['members'].split('|') for r in csv.DictReader(open('data/edudw/sections.csv'))}
fr={r['frag_id']:r for r in csv.DictReader(open('data/edudw/fragments.csv'))}
def dept(sec): return f"D{(int(sec[3:])-1)//30+1}"
def coord(pid,f):
    if pid.startswith('STUDENT:'): role,uid,org='STUDENT',pid.split(':')[1],None
    else: (role,org),uid=pid.split('@'),None
    ids=f['subject_ids'].split('|') if f['subject_ids'] else None
    subs=set(ids) if ids else set(secs[f['section_id']]) if f['kind']=='aggregate' else set()
    if uid and subs=={uid}: srel='self'
    elif ids and any(students[s] for s in ids): srel='other_restricted'
    else: srel='other_public'
    scope=dept(f['section_id'])+'/'+f['section_id']
    orgrel='in_charge' if (org and scope.startswith(org)) else 'outside'
    return role,f['attr'],int(f['tier']),srel,orgrel
# 기본 정책 기준선
tot=C(); bad=[]; rules=C(); byrole=collections.defaultdict(C)
for pid in pids:
    u=we.requester(pid)
    for fid,f in we.frags.items():
        act,rule,why=cl(pe,we,u,[fid],(),5)['verdicts'][fid]
        tot[act]+=1; rules[(act,rule,why if act!='release' else '')]+=1; byrole[pid][act]+=1
        if fid in fr:
            ent=g.permit(*coord(pid,fr[fid]))
            tot['entitled']+=ent
            if ent!=(act=='release'): bad.append((pid,fid,act,rule,why,coord(pid,fr[fid])))
print('기본 정책: ',dict(tot)); print('엔진≠격자(독립 좌표 매핑)',len(bad),bad[:5])
for k,v in rules.most_common(): print('  ',v,k)
for p in pids: print('  ',p,dict(byrole[p]))
# R1 켬과 비교
pk=pe.with_min_group_all(); c2=C()
for pid in pids:
    u=we.requester(pid)
    for fid in we.frags: c2[cl(pk,we,u,[fid],(),5)['verdicts'][fid][0]]+=1
print('R1 켬(k=5):',dict(c2))
# 수신 거부가 섞인 명단
ro=[f for f in fr.values() if f['kind']=='roster' and f['attr']=='NAME']
print('명단 120 중 수신 거부 학생 포함:',sum(any(students[s] for s in f['subject_ids'].split('|')) for f in ro), '| 수신거부 학생 수',sum(students.values()))
print('분반 크기 분포',C(len(m) for m in secs.values()), '학과',C(dept(s) for s in secs))
print('학생당 분반 수',C(sum(s in m for m in secs.values()) for s in students))
print('record 조각 수/분반 구성원 합',sum(len(m) for m in secs.values()))
# 검색·대상 지정
idx=FragmentIndex(we.frags)
gr=Grounder([(s,dept(s)+'/'+s) for s in secs],[(s,'이름'+s) for s in students],'ROOT',set())
for hint,text in [('SEC001','SEC001 분반의 성적 평균'),(None,'SEC001 분반 명단'),('S0062','S0062 학생의 성적'),(None,'S0062 학생의 성적'),(None,'이름S0062 학생의 성적'),('D1','D1 학과 성적 평균'),(None,'전체 성적 평균')]:
    t=gr.ground(hint,text)
    for attr,tier in (('GRADE',1),('GRADE',3),('NAME',2),('ENROLL',2)):
        print(repr(hint),text,'→',t.kind,t.value,t.detail[:30],'|',attr,tier,idx.search(attr,tier,t)[1],idx.search(attr,tier,t)[0][:4])
