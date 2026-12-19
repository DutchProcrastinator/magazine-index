import json,os,sys,time,shutil
S=os.path.dirname(os.path.abspath(__file__))
B=os.path.expanduser("~/mnt/6tb/! Magazines"); SRC=B+"/! 2 Sort"; EN=B+"/! English"
SGD=os.path.expanduser("~/mnt/6tb/! Guides/Strategy Guides (from Magazines)")
p=json.load(open(S+"/plan.json")); egm=open(S+"/egm_ok.txt").read().split("\n") if os.path.exists(S+"/egm_ok.txt") else []
log=open(B+"/sort-moves.tsv","a"); dl=open(B+"/sort-deletes.tsv","a")
def retry(fn,*a):
    for i in range(5):
        try: return fn(*a)
        except OSError as e:
            err=e; time.sleep(2)
    print("FAIL",a,err); return None
def mv(f,destdir):
    s=os.path.join(SRC,f); d=os.path.join(destdir,f)
    if not os.path.exists(s): return
    if os.path.exists(d): print("EXISTS",d); return
    os.makedirs(destdir,exist_ok=True)
    if retry(shutil.move,s,d) is not None: log.write(f"{s}\t{d}\n"); log.flush()
for f,dest in p["moves"]: mv(f,os.path.join(EN,dest))
for f in p["sg"]: mv(f,SGD)
n=0
for f in p["dels"]+[e for e in egm if e]:
    s=os.path.join(SRC,f)
    if os.path.exists(s) and retry(os.remove,s) is None: dl.write(s+"\n"); n+=1
print("deleted",n)
