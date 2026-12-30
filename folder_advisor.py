import csv, ntpath as np, os, queue, sqlite3, threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from advisor_core import (HEADER, COMMON, INBOX, BLOCK, MARKERS, TYPES, norm, key, tokens, local, under,
                          parts, intake, protect, records, analyze)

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
            except (OSError,UnicodeError,csv.Error,ValueError,sqlite3.Error):self.events.put((j,False,'ইনডেক্সের একটি অংশ পড়া যায়নি।'))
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
