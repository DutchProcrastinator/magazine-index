import re,sys,os,collections
def title(f):
    b=os.path.splitext(f)[0]
    t=re.split(r"\s+[-–]?\s*(?:Issue|Iss\.|Vol\.?|Volume|No\.?|Number|#)\s*\d|\s+\(|\s+Issue\b|\s+\d+\s*(?:\(|$)",b,1)[0]
    return t.strip(" -_")
if __name__=="__main__":
    c=collections.Counter(title(l.rstrip("\n")) for l in open(sys.argv[1]))
    for k,v in sorted(c.items(), key=lambda x:x[0].lower()): print(v,k,sep="\t")
