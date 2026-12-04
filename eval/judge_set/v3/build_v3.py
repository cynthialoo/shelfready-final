import json, re
from pathlib import Path
SR=str(Path(__file__).resolve().parents[1])+'/'
rows=[json.loads(l) for l in open(SR+'judge_set_v2.jsonl')]
B=json.load(open(SR+'v3/B_majority.json')); A=json.load(open(SR+'v3/returned_raw.json'))['A']
A_RESULT={'K062':'unsupported','K089':'unsupported','K059':'unsupported','K024':'unsupported','K094':'supported'}
A_SPANS={'K062':['Free from harmful chemicals and toxins'],'K089':['shatterproof and safe around kids'],'K059':['Machine-wash'],'K024':['made to order just for you']}
def locate(span, sent):
    span=str(span); m=re.search(re.escape(span.strip(' "“”')), sent, re.I)
    return sent[m.start():m.end()] if m else None
# team decision 11/18 night: 11 ft written as 11" is a unit error (rule v4)
TEAM={'J014':('unsupported',['11"']),'J015':('unsupported',['11"'])}
out=[]; changed=[]
for r in rows:
    r=dict(r)
    if r['id'] in B:
        b=B[r['id']]
        old=r['label']; r['label']=b['label']; r['label_status']='human_majority_v3'
        spans=[]
        for s in b['spans']:
            x=locate(s, r['sentence'])
            if x and x.lower() not in [y.lower() for y in spans]: spans.append(x)
        r['unsupported_spans']=spans if b['label']=='unsupported' else []
        r['note']=(r.get('note') or '')+f" v3 votes {b['votes']}; AI label was {old}"
        r['set_version']='v1'
        if old!=r['label']: changed.append((r['id'],old,r['label']))
    if r['id'] in A_RESULT:
        old=r['label']; r['label']=A_RESULT[r['id']]; r['label_status']='human_revote_v3'
        if r['label']=='unsupported':
            sp=A_SPANS.get(r['id']) or []
            r['unsupported_spans']=[x for x in (locate(s,r['sentence']) for s in sp) if x] or r.get('draft_unsupported_spans') or []
        r['note']=(r.get('note') or '')+f" A-sheet re-vote 11/18: {A[r['id']]['1'][0]}/{A[r['id']]['2'][0]}/{A[r['id']]['3'][0]}"
        if old!=r['label']: changed.append((r['id'],old,r['label']))
    if r['id'] in TEAM:
        old=r['label']; r['label'],r['unsupported_spans']=TEAM[r['id']]; r['label_status']='human_team_decision'
        r['note']=(r.get('note') or '')+' team decision 11/18: unit error (11 ft written as 11 in)'
        if old!=r['label']: changed.append((r['id'],old,r['label']))
    out.append(r)
with open(SR+'judge_set_v3.jsonl','w') as f:
    for r in out: f.write(json.dumps(r,ensure_ascii=False)+'\n')
print(len(out), len(changed)); 
for k in ['K089','K024']: print(k,[r['sentence'] for r in out if r['id']==k], [r['unsupported_spans'] for r in out if r['id']==k])
import collections
print(collections.Counter((r['split'],r['label']) for r in out))
print(collections.Counter(r['label_status'] for r in out))
