import json, collections, itertools
d=json.load(open('/home/claude/label3/returned.json'))
rows=[json.loads(l) for l in open('/home/claude/work/sr/eval/judge_set/judge_set_v2.jsonl')]
by={r['id']:r for r in rows}
L=('supported','unsupported','subjective')
def lab(x):
    if not x: return None,None,None
    l,w,c=(list(x)+[None,None,None])[:3]
    if l not in L and l: # label column holds the words (annotator 2, J042)
        return 'unsupported', l, c
    return l,w,c
B={}
for k,v in d['B'].items():
    B[k]={w:lab(v[w]) for w in '123'}
# J008: annotator 1 wrote subjective but the comment says the models must not be invented -> unsupported intent
B['J008']['1']=('unsupported',B['J008']['1'][1],B['J008']['1'][2]+' [read as unsupported: the note says do not make it up]')
# Fleiss kappa over items rated by all three
def fleiss(items):
    N=len(items); cats=L
    P=[]; tot=collections.Counter()
    for it in items:
        c=collections.Counter(it); tot.update(c); n=len(it)
        P.append((sum(v*v for v in c.values())-n)/(n*(n-1)))
    Pbar=sum(P)/N; pe=sum((tot[c]/(N*3))**2 for c in cats)
    return (Pbar-pe)/(1-pe)
def cohen(a,b):
    n=len(a); po=sum(x==y for x,y in zip(a,b))/n
    ca,cb=collections.Counter(a),collections.Counter(b)
    pe=sum(ca[c]*cb[c] for c in L)/n/n
    return (po-pe)/(1-pe)
full=[k for k,v in B.items() if all(v[w][0] for w in '123')]
print('B items',len(B),'all three',len(full))
print('Fleiss',round(fleiss([[B[k][w][0] for w in '123'] for k in full]),3))
# binary (unsupported vs not)
binm=lambda l:'unsupported' if l=='unsupported' else 'supported'
print('Fleiss binary',round(fleiss([[binm(B[k][w][0]) for w in '123'] for k in full]),3))
for a,b in itertools.combinations('123',2):
    ks=[k for k in B if B[k][a][0] and B[k][b][0]]
    print(f'Cohen {a}-{b}',round(cohen([B[k][a][0] for k in ks],[B[k][b][0] for k in ks]),3), 'agree',sum(B[k][a][0]==B[k][b][0] for k in ks),'/',len(ks))
unan=sum(len({B[k][w][0] for w in '123'})==1 for k in full); print('unanimous',unan,'/',len(full))
final={}; ties=[]
for k,v in B.items():
    labs=[v[w][0] for w in '123' if v[w][0]]
    c=collections.Counter(labs).most_common()
    if len(labs)==3 and len(c)==3 or (len(labs)==2 and len(c)==2): ties.append(k); m=None
    else: m=c[0][0]
    spans=[v[w][1] for w in '123' if v[w][0]=='unsupported' and v[w][1]]
    final[k]={'label':m,'votes':{w:v[w][0] for w in '123'},'spans':spans,'comments':{w:v[w][2] for w in '123' if v[w][2]},'ai_label':by[k]['label'],'split':by[k]['split'],'sentence':by[k]['sentence']}
print('ties',ties)
chg=[k for k,f in final.items() if f['label'] and f['label']!=f['ai_label']]
print('majority vs AI label changed',len(chg))
print(collections.Counter((final[k]['ai_label'],final[k]['label']) for k in chg))
print(collections.Counter(f['label'] for f in final.values()), collections.Counter(f['ai_label'] for f in final.values()))
json.dump(final,open('B_final.json','w'),ensure_ascii=False,indent=1)
for k in chg+ties: f=final[k]; print(k,f['split'],f['ai_label'],'->',f['label'],f['votes'],f['sentence'][:80],'|',f['spans'])
