"""Folder advice logic (no Tkinter). Reads only the index; never moves or changes files."""
import ntpath as np, re, unicodedata
from collections import defaultdict, Counter
from index_core import HEADER, norm, local, iter_rows
COMMON=set('app file files copy final new old draft backup archive downloads desktop inbox version report update data folder index content temp test sample work notes project projects'.split())
INBOX={'downloads','desktop','inbox','incoming','unsorted'}
BLOCK={'windows','program files','program files (x86)','programdata','appdata','node_modules','.git','venv','.dart_tool','site-packages','models','voices','audio','out','.cache','backup','backups','archive','archives','$recycle.bin','system volume information'}
MARKERS={'package.json','pubspec.yaml','pyproject.toml','cargo.toml','go.mod','composer.json','pom.xml','project_status.md'}
TYPES={'.pdf','.docx','.doc','.xlsx','.xls','.csv','.txt','.md','.pptx','.ppt','.png','.jpg','.jpeg','.webp'}
def key(s):return norm(np.normpath(s))
def tokens(s):
    raw=''.join(c if unicodedata.category(c)[0] in 'LMN' else ' ' for c in norm(s))
    return {w for w in raw.split() if len(w)>=3 and w not in COMMON and any(c.isalpha() for c in w) and not re.fullmatch(r'v\d+',w)}
def under(p,r):return p==r or p.startswith(r.rstrip('\\')+'\\')
def parts(s):return set(key(s).split('\\'))
def intake(s):return bool(parts(s)&INBOX)
def protect(s,projects,roots=()):
    p=key(s)
    if parts(p)&BLOCK or any(x.startswith('.venv') or re.search(r'(?<!\w)(backup|archive|ব্যাকআপ|আর্কাইভ)(?!\w)',x) for x in parts(p)) or any(under(p,r) for r in roots):return True
    while True:
        if p in projects:return True
        q=np.dirname(p)
        if p==q:return False
        p=q
def records(paths,stop):
    for r in iter_rows(paths,stop):
        if local(r[4]):yield r[4],r[3],norm(r[2]),r[5]

def analyze(paths,folder,stop,progress=lambda s:None,protected_paths=()):
    roots=tuple(key(p) for p in protected_paths)
    here=key(folder); n=0;src=[];projects=set()
    progress('ফোল্ডারের সরাসরি ফাইলগুলো খুঁজছি…')
    for p,f,x,z in records(paths,stop):
        k=key(f)
        if norm(np.basename(p)) in MARKERS:projects.add(k)
        if k==here:
            n+=1
            if len(src)<160:src.append((p,f,x,z))
    if not src or stop.is_set():return n,[],False
    keyword=defaultdict(list); identical=defaultdict(list)
    for i,(p,f,x,z) in enumerate(src):
        identical[norm(np.basename(p))].append(i)
        for w in tokens(np.splitext(np.basename(p))[0]):keyword[w].append(i)
    outside=defaultdict(dict); incoming={}; output=[]
    def add(score,kind,a,b,target,why):
        output.append((score,kind,a,b,target,why))
        if len(output)>360:
            output.sort(key=lambda t:-t[0]);del output[120:]
    blocked=protect(folder,projects,roots); folderwords=tokens(np.basename(folder))
    progress('অন্য ফোল্ডারের নাম, ধরন ও পাথের মিল খুঁজছি…')
    for p,f,x,z in records(paths,stop):
        fd=key(f)
        if under(fd,here):continue
        exact=identical.get(norm(np.basename(p)),[])
        if exact:
            for i in exact:
                a,_,_,a_size=src[i]
                why='একই নাম ও সাইজ' if a_size and a_size==z else 'একই নাম'
                add(95,'একই নাম',a,p,'',why+'। হুবহু কপি কি না যাচাই হয়নি।')
            continue
        wt=tokens(np.splitext(np.basename(p))[0])
        hits=Counter(i for w in wt for i in keyword.get(w,[]))
        for i,h in hits.most_common(3):
            if h<2:break
            a,af,ax,_=src[i]
            if not x or x!=ax:continue
            overlap=', '.join(sorted(wt & tokens(np.splitext(np.basename(a))[0]))[:4])
            add(40+h,'সম্পর্কিত',a,p,'',f'নামে মিল: {overlap}; ধরন {x}। আসল লিংক যাচাই হয়নি।')
            if blocked or x not in TYPES or protect(f,projects,roots):continue
            if intake(af) and not intake(f) and wt & tokens(np.basename(fd)):
                d=outside[i]
                if fd in d or len(d)<10:
                    g=d.setdefault(fd,{})
                    if len(g)<3:g[key(p)]=(p,f)
            if not intake(af) and intake(f) and wt & folderwords:
                k=key(p)
                if k in incoming or len(incoming)<200:
                    incoming.setdefault(k,(p,{}))[1][i]=a
    for i,opts in outside.items():
        ranked=sorted(((-len(v),k,v) for k,v in opts.items() if len(v)>=2),key=lambda m:m[:2])
        if ranked and (len(ranked)==1 or ranked[0][0]!=ranked[1][0]):
            p,f=next(iter(ranked[0][2].values()))
            add(130,'বাইরে রাখার প্রস্তাব',src[i][0],p,f,'ওই ফোল্ডারে অন্তত দুইটি একই বিষয়ের একই ধরনের ফাইল আছে। আগে যাচাই করুন।')
    for p,refs in incoming.values():
        if len(refs)>=2:add(130,'এখানে রাখার প্রস্তাব',p,next(iter(refs.values())),folder,'এই ফোল্ডারে অন্তত দুইটি একই বিষয়ের একই ধরনের ফাইল আছে। আগে যাচাই করুন।')
    ordered=list(dict.fromkeys(sorted(output,key=lambda t:(-t[0],t[2],t[3]))))
    return n,ordered[:120],len(ordered)>120 or n>160

