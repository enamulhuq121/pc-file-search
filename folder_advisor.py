import csv, ntpath as np, os, queue, re, threading, unicodedata
from collections import defaultdict, Counter
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HEADER=['Drive','File name','Extension','Folder','Full path','Bytes','Modified (local)','Attributes']
COMMON=set('app file files copy final new old draft backup archive downloads desktop inbox version report update data folder index content temp test sample work notes project projects'.split())
INBOX={'downloads','desktop','inbox','incoming','unsorted'}
BLOCK={'windows','program files','program files (x86)','programdata','appdata','node_modules','.git','venv','.dart_tool','site-packages','models','voices','audio','out','.cache','backup','backups','archive','archives','$recycle.bin','system volume information'}
MARKERS={'package.json','pubspec.yaml','pyproject.toml','cargo.toml','go.mod','composer.json','pom.xml','project_status.md'}
TYPES={'.pdf','.docx','.doc','.xlsx','.xls','.csv','.txt','.md','.pptx','.ppt','.png','.jpg','.jpeg','.webp'}
def norm(s):return unicodedata.normalize('NFC',s).casefold()
def key(s):return norm(np.normpath(s))
def tokens(s):
    raw=''.join(c if unicodedata.category(c)[0] in 'LMN' else ' ' for c in norm(s))
    return {w for w in raw.split() if len(w)>=3 and w not in COMMON and any(c.isalpha() for c in w) and not re.fullmatch(r'v\d+',w)}
def local(s):return bool(re.match(r'^[A-Za-z]:\\',s))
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
    for path in paths:
        if stop.is_set():return
        with path.open(encoding='utf-8-sig',newline='') as f:
            rows=csv.reader(f)
            if next(rows,None)!=HEADER:raise ValueError('invalid CSV header')
            for i,r in enumerate(rows):
                if i%2048==0 and stop.is_set():return
                if len(r)!=8:raise ValueError('invalid CSV row')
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

class Advisor:
    def __init__(self,parent,paths,folder='',protected_paths=()):
        self.paths=paths;self.protected_paths=tuple(protected_paths);self.events=queue.Queue();self.stop=None;self.job=0;self.rows={}
        self.win=tk.Toplevel(parent);self.win.title('EnamNotes | ফোল্ডার বিশ্লেষণ');self.win.geometry('1120x610');self.win.minsize(750,380);self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.folder=tk.StringVar(value=folder);self.status=tk.StringVar(value='ফোল্ডার বেছে বিশ্লেষণ চাপুন। সাবফোল্ডার আলাদা করে বাছুন।');self.detail=tk.StringVar()
        base=ttk.Frame(self.win,padding=12);base.pack(fill='both',expand=True)
        ttk.Label(base,text='ফোল্ডার বিশ্লেষণ',font=('Nirmala UI',20,'bold')).pack(anchor='w')
        ttk.Label(base,text='ইনডেক্সের নাম, ধরন ও পাথের মিল। কোনো ফাইল সরানো হয় না।').pack(anchor='w')
        bar=ttk.Frame(base);bar.pack(fill='x',pady=8)
        e=ttk.Entry(bar,textvariable=self.folder);e.pack(side='left',fill='x',expand=True);e.bind('<Return>',lambda _:self.go())
        for label,fun in [('ফোল্ডার বাছুন',self.choose),('বিশ্লেষণ',self.go),('থামান',self.cancel)]:ttk.Button(bar,text=label,command=fun).pack(side='left',padx=4)
        ttk.Label(base,textvariable=self.status).pack(anchor='w')
        grid=ttk.Frame(base);grid.pack(fill='both',expand=True,pady=6);grid.grid_rowconfigure(0,weight=1);grid.grid_columnconfigure(0,weight=1)
        cols=('kind','file','match','target');self.tree=ttk.Treeview(grid,columns=cols,show='headings',selectmode='browse')
        for k,t,w in zip(cols,['সাজেশন','ফাইল','সম্পর্কিত ফাইল','সম্ভাব্য গন্তব্য'],[170,340,340,260]):
            self.tree.heading(k,text=t);self.tree.column(k,width=w,stretch=True)
        sy=ttk.Scrollbar(grid,orient='vertical',command=self.tree.yview);sx=ttk.Scrollbar(grid,orient='horizontal',command=self.tree.xview)
        self.tree.config(yscrollcommand=sy.set,xscrollcommand=sx.set);self.tree.grid(row=0,column=0,sticky='nsew');sy.grid(row=0,column=1,sticky='ns');sx.grid(row=1,column=0,sticky='ew')
        self.tree.bind('<<TreeviewSelect>>',lambda _:self.select())
        ttk.Label(base,textvariable=self.detail,wraplength=700).pack(anchor='w')
        bottom=ttk.Frame(base);bottom.pack(fill='x')
        ttk.Button(bottom,text='সাজেশন কপি',command=self.copy).pack(side='left')
        ttk.Button(bottom,text='গন্তব্য বা মিলের ফোল্ডার দেখুন',command=self.open_folder).pack(side='left',padx=6)
        self.win.after(80,self.poll)
    def choose(self):
        p=filedialog.askdirectory(parent=self.win,title='ফোল্ডার বাছুন')
        if p:self.folder.set(np.normpath(p));self.go()
    def go(self):
        folder=np.normpath(self.folder.get().strip().strip('"'))
        if not local(folder):self.status.set('লোকাল ড্রাইভের পূর্ণ ফোল্ডার পাথ দিন।');return
        if self.stop:self.stop.set()
        self.job+=1;j=self.job;stop=self.stop=threading.Event()
        self.tree.delete(*self.tree.get_children());self.rows.clear();self.detail.set('');self.status.set('বিশ্লেষণ চলছে…')
        def work():
            try:self.events.put((j,True,analyze(self.paths,folder,stop,lambda s:self.events.put((j,False,s)),self.protected_paths)))
            except (OSError,UnicodeError,csv.Error,ValueError):self.events.put((j,False,'ইনডেক্সের একটি অংশ পড়া যায়নি।'))
        threading.Thread(target=work,daemon=True).start()
    def cancel(self):
        if self.stop:self.stop.set()
        self.job+=1;self.status.set('বিশ্লেষণ থামানো হয়েছে।')
    def poll(self):
        while not self.events.empty():
            j,done,value=self.events.get_nowait()
            if j!=self.job:continue
            if not done:self.status.set(value);continue
            n,rows,more=value
            for r in rows:self.rows[self.tree.insert('','end',values=r[1:5])]=r
            self.status.set((f'{n}টি সরাসরি ফাইল; {len(rows)}টি ফল।' + (' তালিকা সীমিত। ছোট ফোল্ডার বাছুন।' if more else '')) if n else 'ইনডেক্সে সরাসরি কোনো ফাইল নেই। সাবফোল্ডার আলাদা করে বাছুন।')
        self.win.after(80,self.poll)
    def selected(self):
        s=self.tree.selection();return self.rows.get(s[0]) if s else None
    def select(self):
        r=self.selected();self.detail.set(r[5] if r else '')
    def copy(self):
        r=self.selected()
        if r:self.win.clipboard_clear();self.win.clipboard_append('\n'.join(r[1:]))
    def open_folder(self):
        r=self.selected()
        if not r:return
        p=r[4] or np.dirname(r[3])
        if not local(p) or not os.path.isdir(p):
            messagebox.showinfo('ফোল্ডার পাওয়া যায়নি','এটি পুরোনো ইনডেক্সের পাথ।',parent=self.win);return
        try:os.startfile(p,'explore')
        except OSError:messagebox.showerror('ফোল্ডার খুলতে পারিনি','পাথ কপি করে File Explorer-এ চেষ্টা করুন।',parent=self.win)
    def close(self):
        if self.stop:self.stop.set()
        self.win.destroy()

def test():
    from pathlib import Path
    import tempfile,time
    inbox=r'C:\Users\me\Downloads';dest=r'C:\Work\কমিটি বাজেট';project=r'C:\Work\Project'
    name='কমিটি বাজেট জুলাই.pdf'
    examples=[(inbox,name),(dest,'কমিটি বাজেট জানুয়ারি.pdf'),(dest,'কমিটি বাজেট ফেব্রুয়ারি.pdf'),(r'E:\Archive',name),(project,'package.json'),(project+r'\docs','কমিটি বাজেট মার্চ.pdf')]
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'C-001.csv'
        with p.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(HEADER)
            for folder,fn in examples:w.writerow(['C',fn,np.splitext(fn)[1],folder,np.join(folder,fn),'10','',''])
        stop=threading.Event();original=p.read_bytes()
        n,a,_=analyze([p],inbox,stop);assert n==1 and any(r[1]=='বাইরে রাখার প্রস্তাব' and r[4]==dest for r in a)
        assert any(r[1]=='একই নাম' and not r[4] for r in a)
        n,a,_=analyze([p],dest,stop);assert n==2 and any(r[1]=='এখানে রাখার প্রস্তাব' and r[4]==dest for r in a)
        assert all(not r[4] for r in analyze([p],project+r'\docs',stop)[1])
        assert analyze([p],r'C:\none',stop)[0]==0
        root=tk.Tk();root.withdraw();ui=Advisor(root,[p],inbox);ui.win.withdraw();ui.go()
        end=time.monotonic()+5
        while not ui.rows and time.monotonic()<end:root.update();time.sleep(.02)
        assert ui.rows;ui.tree.selection_set(next(iter(ui.rows)));ui.copy();assert 'কমিটি' in root.clipboard_get()
        ui.close();root.destroy();assert p.read_bytes()==original
    print('PASS: Unicode, two directions, same-name caution, protected project, empty folder, GUI and copy, zero source writes')
if __name__=='__main__':test()
