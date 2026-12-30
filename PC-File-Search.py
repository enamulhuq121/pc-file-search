import csv, os, queue, re, sqlite3, sys, threading, time

from pathlib import Path

from tkinter import Tk, StringVar, ttk, messagebox

import tkinter as tk



BASE=Path(__file__).resolve().parent

from index_core import (LIMIT, HEADER, Index, norm, paths_index, load_index, bangla_date,
                        find, find_folders, find_inside)

READ_ERRORS=(OSError,UnicodeError,csv.Error,ValueError,sqlite3.Error)

from project_view import ProjectView


from folder_map import FolderMap
from project_view import load_catalog


class Search:

    def __init__(self,root,paths,total,folder_scope=None,day=None):

        if not isinstance(paths,Index): paths=Index(paths)

        self.root=root; self.paths=paths; self.day=day; self.total=total; self.folder_scope=folder_scope; self.page=0; self.has_more=False; self.last_q=None

        self.events=queue.Queue(); self.stop=None; self.job=0; self.result_folder=False

        self.q=StringVar(); self.drive=StringVar(value='সব'); self.mode=StringVar(value='নাম ও পাথ')

        self.status=StringVar(value=f'{total:,} পাথের ইনডেক্স থেকে খুঁজুন।'); self.path=StringVar()

        root.title('ফোল্ডারের ফাইল | EnamNotes' if folder_scope else 'EnamNotes PC File Search'); root.geometry('1100x580'); root.minsize(750,380)

        style=ttk.Style(root); style.configure('Treeview',font=('Nirmala UI',11),rowheight=26)

        style.configure('Treeview.Heading',font=('Nirmala UI',11,'bold'))

        root.option_add('*Font',('Nirmala UI',11))

        panel=ttk.Frame(root,padding=14);panel.pack(fill='both',expand=True)

        ttk.Label(panel,text='ফোল্ডারের ফাইল' if folder_scope else 'ফাইল খুঁজুন',font=('Nirmala UI',21,'bold'),foreground='#086348').pack(anchor='w')

        ttk.Label(panel,text='২১ ডিসেম্বর ২০২৬-এর লোকাল ইনডেক্স। নতুন ফাইল নিজে থেকে যোগ হয় না।').pack(anchor='w')
        if folder_scope: ttk.Label(panel,text=folder_scope,wraplength=700).pack(anchor='w')

        bar=ttk.Frame(panel);bar.pack(fill='x',pady=12)

        entry=ttk.Entry(bar,textvariable=self.q);entry.pack(side='left',fill='x',expand=True)

        if not folder_scope:
            ttk.Combobox(bar,textvariable=self.mode,values=['নাম ও পাথ','শুধু নাম','শুধু ফোল্ডার'],state='readonly',width=12).pack(side='left',padx=5)

        if not folder_scope:
            ttk.Combobox(bar,textvariable=self.drive,values=['সব']+paths.drives(),state='readonly',width=5).pack(side='left')

        ttk.Button(bar,text='খুঁজুন',command=self.start).pack(side='left',padx=5)

        ttk.Button(bar,text='থামান',command=self.cancel).pack(side='left')

        ttk.Label(panel,textvariable=self.status).pack(anchor='w',pady=(0,6))

        f=ttk.Frame(panel); f.pack(fill='both',expand=True)

        cols=('name','drive','path','size','modified')

        self.tree=ttk.Treeview(f,columns=cols,show='headings',selectmode='browse')

        for key,label,w in zip(cols,['ফাইলের নাম','ড্রাইভ','পুরো পাথ','বাইট','পরিবর্তনের সময়'],[225,65,535,100,160]):

            self.tree.heading(key,text=label);self.tree.column(key,width=w,stretch=key in ('name','path'),anchor='e' if key=='size' else 'w')

        y=ttk.Scrollbar(f,orient='vertical',command=self.tree.yview);x=ttk.Scrollbar(f,orient='horizontal',command=self.tree.xview)

        self.tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)

        f.grid_columnconfigure(0,weight=1);f.grid_rowconfigure(0,weight=1)

        self.tree.grid(row=0,column=0,sticky='nsew');y.grid(row=0,column=1,sticky='ns');x.grid(row=1,column=0,sticky='ew')

        opt=ttk.Frame(panel);opt.pack(fill='x',pady=(8,0))

        ttk.Entry(opt,textvariable=self.path,state='readonly').pack(side='left',fill='x',expand=True)

        ttk.Button(opt,text='পাথ কপি',command=self.copy).pack(side='left',padx=6)

        ttk.Button(opt,text='ফোল্ডার খুলুন',command=self.open_folder).pack(side='left')

        self.tree.bind('<<TreeviewSelect>>',self.select)

        self.tree.bind('<Double-1>',lambda e: self.open_folder() if self.tree.identify_row(e.y) else None)

        if folder_scope:
            self.prev=ttk.Button(bar,text='আগের পাতা',command=lambda:self.turn(-1),state='disabled');self.prev.pack(side='left',padx=3)
            self.next=ttk.Button(bar,text='পরের পাতা',command=lambda:self.turn(1),state='disabled');self.next.pack(side='left')
        else: ttk.Button(opt,text='ভেতরের ফাইল',command=self.contents).pack(side='left',padx=4)
        if not self.folder_scope:
            ttk.Button(opt,text='সম্পর্ক দেখুন',command=self.open_folder_map).pack(side='left',padx=4)
        if not self.folder_scope:
            ttk.Button(opt,text='প্রজেক্ট অনুযায়ী',command=self.open_projects).pack(side='left',padx=4)

        ttk.Button(opt,text='ফোল্ডার বিশ্লেষণ',command=self.open_advisor).pack(side='left',padx=6)


        entry.bind('<Return>',lambda _:self.start());entry.focus_set()

        root.protocol('WM_DELETE_WINDOW',self.close);self.poll_timer=root.after(65,self.poll)
        if folder_scope: self.start()
        else: threading.Thread(target=self.warm,daemon=True).start()

    def warm(self):

        try: self.paths.ensure()

        except READ_ERRORS: pass

    def select(self,_=None):

        ids=self.tree.selection(); self.path.set(self.tree.item(ids[0],'values')[2] if ids else '')

    def copy(self):

        if self.path.get(): self.root.clipboard_clear();self.root.clipboard_append(self.path.get())

    def open_folder(self):

        p=self.path.get()

        if not p or not re.match(r'^[A-Za-z]:\\',p): return

        parent=p if self.result_folder else os.path.dirname(p)

        if not os.path.isdir(parent):

            messagebox.showinfo('ফোল্ডার পাওয়া যায়নি','ইনডেক্সে ছিল, কিন্তু এখন ফোল্ডার বা ড্রাইভটি পাওয়া যাচ্ছে না।');return

        try: os.startfile(parent,'explore')

        except OSError: messagebox.showerror('ফোল্ডার খুলতে পারিনি','পাথ কপি করে File Explorer-এ চেষ্টা করুন।')

    def cancel(self):

        if self.stop: self.stop.set()

        self.job+=1; self.status.set('সার্চ থামানো হয়েছে।')

    def close(self):

        if self.stop: self.stop.set()

        self.root.after_cancel(self.poll_timer)
        self.root.destroy()

    def open_projects(self):
        try:
            self.project_view = ProjectView(self.root, BASE / 'Project-Folders.json',
                         lambda path: Search(tk.Toplevel(self.root), self.paths, self.total, path, self.day))
        except (OSError, ValueError) as exc:
            messagebox.showerror('প্রজেক্ট তালিকা খুলতে পারিনি', str(exc), parent=self.root)

    def open_advisor(self):
        from folder_advisor import Advisor
        current = self.path.get()
        folder = (current if self.result_folder else os.path.dirname(current)) if current else ''
        try:
            roots = [p for group in load_catalog(BASE/'Project-Folders.json').values() for p in group]
        except (OSError, ValueError) as exc:
            messagebox.showerror('প্রজেক্ট তালিকা খুলতে পারিনি', str(exc))
            return
        Advisor(self.root, self.paths, folder, roots)

    def open_folder_map(self):
        p=self.path.get()
        if not p or not self.result_folder:
            self.status.set('শুধু ফোল্ডার মোডে খুঁজে আগে একটি ফোল্ডার বাছুন।');return
        try:
            project_paths=[q for paths in load_catalog(BASE/'Project-Folders.json').values() for q in paths]
        except (OSError, ValueError):
            project_paths=[]
        self.folder_map=FolderMap(self.root,p,
                lambda term, stop:find(self.paths,term,mode='folder',stop=stop,limit=30),
                project_paths)

    def contents(self):
        p=self.path.get()
        if not p or not self.result_folder:
            self.status.set('শুধু ফোল্ডার মোডে খুঁজে একটি ফোল্ডার বাছুন।');return
        Search(tk.Toplevel(self.root),self.paths,self.total,p,self.day)
    def turn(self,d):
        if (d<0 and self.page>0) or (d>0 and self.has_more): self.start(self.page+d)
    def start(self,page=0):

        term=self.q.get().strip()
        if self.folder_scope:
            if term!=self.last_q:page=0
            self.last_q=term;self.page=page;self.has_more=False
            self.prev.configure(state='disabled');self.next.configure(state='disabled')

        if not term and not self.folder_scope: self.status.set('ফাইলের নাম বা পাথের কিছু অংশ লিখুন।');return

        if self.stop: self.stop.set()

        self.job+=1; job=self.job

        stop=self.stop=threading.Event()

        d=self.drive.get();d='' if d=='সব' else d

        m={'শুধু নাম':'name','শুধু ফোল্ডার':'folder'}.get(self.mode.get(),'path')

        self.result_folder=(m=='folder')

        self.tree.delete(*self.tree.get_children());self.path.set('');self.status.set('ইনডেক্সে খুঁজছি…' if self.paths.ready else 'প্রথমবার ইনডেক্স গুছিয়ে নিচ্ছি, একটু সময় লাগবে…')

        def work():

            try: self.events.put((job,find_inside(self.paths,self.folder_scope,term,stop,page=page) if self.folder_scope else find(self.paths,term,d,m,stop),None))

            except (OSError,UnicodeError,csv.Error,ValueError): self.events.put((job,None,'ইনডেক্স পড়তে সমস্যা হয়েছে। Data ফোল্ডারটি আগের জায়গায় আছে কি না দেখুন।'))

        threading.Thread(target=work,daemon=True).start()

    def poll(self):

        while not self.events.empty():

            job,result,err=self.events.get_nowait()

            if job!=self.job: continue

            if err: self.status.set(err);continue

            rows,more=result

            for row in rows: self.tree.insert('','end',values=row)

            if self.folder_scope:
                self.has_more=more
                self.prev.configure(state='normal' if self.page else 'disabled'); self.next.configure(state='normal' if more else 'disabled')
                self.status.set(f'পাতা {self.page+1}: {len(rows)}টি সরাসরি ফাইল। ভেতরের সাবফোল্ডার ধরা হয়নি।');continue
            self.status.set(f'প্রথম {len(rows)}টি মিল। আরও নির্দিষ্ট করে লিখলে বাকি ফল পাওয়া সহজ হবে।' if more else f'{len(rows)}টি মিল পাওয়া গেছে।' if rows else ('ইনডেক্সে মেলা ফোল্ডার নেই। খালি ফোল্ডার তালিকায় নেই।' if self.result_folder else 'এই ইনডেক্সে কোনো মিল পাওয়া যায়নি।'))

        self.poll_timer=self.root.after(65,self.poll)

def test():

    import tempfile


    h=['Drive','File name','Extension','Folder','Full path','Bytes','Modified (local)','Attributes']

    key='ক্লাস ১, Intro [v2].srt'

    with tempfile.TemporaryDirectory(dir=BASE) as td:

        p=Path(td)/'C-001.csv'

        with p.open('w',encoding='utf-8-sig',newline='') as f:

            fixture=csv.writer(f);fixture.writerow(h)

            for folder in ['C:\\demo','C:\\archive']:

                fixture.writerow(['C',key,'.srt',folder,folder+'\\'+key,6,'2026-12-21',''])

        assert len(find([p],'INTRO [v2]','C','name')[0])==2

        assert len(find([p],'ক্লাস ১, intro','C')[0])==2

        assert len(find([p],r'\ARCHIVE','C')[0])==1

        assert not find([p],'intro','D')[0]

        assert find([p],'intro','C',limit=1)[1]

        assert not find([p],'no-such-file')[0]

        root=Tk();root.withdraw();ui=Search(root,[p],2);ui.q.set('INTRO [v2]');ui.start()

        expire=time.monotonic()+5

        while not ui.tree.get_children() and time.monotonic()<expire:

            root.update();time.sleep(.02)

        assert len(ui.tree.get_children())==2

        ui.tree.selection_set(ui.tree.get_children()[0]);ui.select();assert ui.path.get().endswith(key)

        ui.copy();assert root.clipboard_get()==ui.path.get()

        root.destroy()

    print('PASS: synthetic search, Tk results and clipboard')

if __name__=='__main__':

    if '--test' in sys.argv: test()

    else:

        root=Tk()

        try:
            index,total,day=load_index(BASE)
            Search(root,index,total,day=day)

        except (OSError,ValueError,KeyError,TypeError) as exc:

            root.withdraw();messagebox.showerror('ইনডেক্স খুলতে পারিনি',str(exc));root.destroy()

        else: root.mainloop()
