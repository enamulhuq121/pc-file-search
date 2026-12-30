"""Local read-only folder map and file comparison window."""
import ntpath
import os
import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from advisor_core import protect
from folder_compare import (MATCH, LIMIT, HASH_LIMIT, path_key, name_key, local_path, is_link,
                            verified_relation, root_link_target, manifest, compare, file_hash)


class FolderMap:
    def __init__(self, parent, source, search, protected_paths=()):
        self.source = source
        self.search = search
        self.protected = {name_key(ntpath.normpath(p)) for p in protected_paths}
        self.target = ""
        self.rows = {}
        self.candidates = {}
        self.result = None
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.win = w = tk.Toplevel(parent)
        w.title("ফোল্ডার সম্পর্ক ও তুলনা")
        w.geometry("1010x720")
        w.minsize(690, 515)
        body = ttk.Frame(w, padding=10)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="বামের ফোল্ডার: "+source, wraplength=670).pack(anchor="w")
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=4)
        self.query = tk.StringVar(w, value=ntpath.basename(source.rstrip("\\/")))
        field = ttk.Entry(bar, textvariable=self.query)
        field.pack(side="left", fill="x", expand=True)
        field.bind("<Return>", lambda _: self.lookup())
        self.lookup_button = ttk.Button(bar, text="ইনডেক্সে মিল খুঁজুন", command=self.lookup)
        self.lookup_button.pack(side="left", padx=4)
        self.browse_button = ttk.Button(bar, text="অন্য ফোল্ডার বাছুন", command=self.browse)
        self.browse_button.pack(side="left")
        self.list = ttk.Treeview(body, columns=("type","path"), show="headings", height=4, selectmode="browse")
        self.list.heading("type", text="সম্ভাব্য সম্পর্ক")
        self.list.heading("path", text="তুলনার ফোল্ডার")
        self.list.column("type", width=170, stretch=False)
        self.list.pack(fill="x")
        self.list.bind("<<TreeviewSelect>>", self.choose)
        self.list.bind("<Double-1>", lambda _: self.start_compare())
        self.list.bind("<Return>", lambda _: self.start_compare())
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=4)
        self.compare_button = ttk.Button(actions, text="পাশাপাশি তুলনা", command=self.start_compare)
        self.compare_button.pack(side="left")
        self.hash_button = ttk.Button(actions, text="বাছাই করা ফাইল হ্যাশ মিলান", command=self.verify_row)
        self.hash_button.pack(side="left", padx=6)
        self.hash_button.state(["disabled"])
        self.diagram = tk.Canvas(body, height=72, background="#f2f6fb", highlightthickness=0)
        self.diagram.pack(fill="x")
        self.diagram.bind("<Configure>", lambda _: self.draw())
        ttk.Label(body, text="টানা রেখা: যাচাই করা Windows লিংক  |  ড্যাশ: তুলনার প্রার্থী, আসল লিংক প্রমাণিত নয়").pack(anchor="w", pady=2)
        self.status = tk.StringVar(w)
        ttk.Label(body, textvariable=self.status, wraplength=675).pack(anchor="w")
        pane = ttk.Frame(body)
        pane.pack(fill="both", expand=True, pady=(4,0))
        self.table = ttk.Treeview(pane, columns=("path","state","left","right"), show="headings", selectmode="browse")
        for key, label, width in [("path","ফাইলের আপেক্ষিক পাথ",305),("state","পার্থক্য",275),
                                  ("left","বামে (বাইট)",110),("right","ডানে (বাইট)",110)]:
            self.table.heading(key,text=label)
            self.table.column(key,width=width,minwidth=80)
        sy = ttk.Scrollbar(pane, command=self.table.yview)
        sx = ttk.Scrollbar(pane, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        sy.pack(side="right",fill="y")
        sx.pack(side="bottom",fill="x")
        self.table.pack(fill="both", expand=True)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.pending = None
        self.timer = w.after(60,self.poll)
        self.lookup()

    def draw(self):
        c=self.diagram
        c.delete("all")
        width=max(520,c.winfo_width())
        x=width//2
        c.create_rectangle(10,10,x-42,62,fill="#fff",outline="#94a3b8")
        c.create_rectangle(x+42,10,width-10,62,fill="#fff",outline="#94a3b8")
        for cx,p in ((x//2-16,self.source),(x+(width-x)//2+16,self.target)):
            c.create_text(cx,35,text=(ntpath.splitdrive(p)[0]+"  "+ntpath.basename(p.rstrip("\\/")) if p else "ফোল্ডার বাছুন"),
                          width=x-68, fill="#172554",justify="center")
        if self.target:
            opts={"width":3,"fill":"#087650"} if self.result is True else {"dash":(6,4),"width":3,"fill":"#52627b"}
            c.create_line(x-42,35,x+42,35,**opts)

    def state(self, active):
        for button in (self.lookup_button,self.browse_button,self.compare_button):
            button.state(["disabled" if active else "!disabled"])
        self.hash_button.state(["disabled" if active or not self.rows else "!disabled"])

    def launch(self, kind, fn):
        if self.pending:
            return
        self.pending=kind
        self.state(True)
        def worker():
            try:
                self.events.put((kind,fn(),None))
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
                self.events.put((kind,None,str(e)))
        threading.Thread(target=worker,daemon=True).start()

    def lookup(self):
        if self.pending:
            return
        term=self.query.get().strip()
        self.status.set("আগের ইনডেক্সে মিল খুঁজছি…")
        def work():
            rows, more = self.search(term,self.stop)
            target = root_link_target(self.source)
            paths = [(row[2],"নাম মেলে") for row in rows]
            if target:
                paths.insert(0,(target,"যাচাই করা লিংকের লক্ষ্য"))
            return paths,more
        self.launch("lookup",work)

    def add(self,p,label):
        p=ntpath.normpath(p) if os.name=="nt" else os.path.normpath(p)
        if path_key(p)==path_key(self.source):
            return None
        for item,old in self.candidates.items():
            if path_key(p)==path_key(old):
                return item
        i=self.list.insert("","end",values=(label,p))
        self.candidates[i]=p
        return i

    def choose(self,_=None):
        if self.pending:
            return
        rows=self.list.selection()
        if rows and self.candidates.get(rows[0])!=self.target:
            self.set_target(self.candidates[rows[0]])

    def set_target(self,p):
        self.target=p
        self.result=None
        self.rows.clear()
        self.table.delete(*self.table.get_children())
        self.draw()
        self.state(False)
        self.status.set("পাশাপাশি তুলনা চাপুন।")

    def browse(self):
        if self.pending:
            return
        p=filedialog.askdirectory(parent=self.win,mustexist=True)
        if p:
            i=self.add(p,"হাতে বাছাই")
            if i:
                self.list.selection_set(i)
                self.list.see(i)
                self.set_target(self.candidates[i])
                self.start_compare()
            else:
                self.status.set("একই পাথের বদলে অন্য ফোল্ডার বাছুন।")

    def start_compare(self):
        if self.pending:
            return
        self.choose()
        if not self.target:
            self.status.set("তালিকা থেকে বা ব্রাউজ করে দ্বিতীয় ফোল্ডার বাছুন।")
            return
        a,b=self.source,self.target
        self.status.set("দুই ফোল্ডারের লোকাল ফাইল তালিকা মিলিয়ে দেখছি…")
        self.launch("compare",lambda:compare(a,b,self.stop))

    def verify_row(self):
        ids=self.table.selection()
        if self.pending or not ids or ids[0] not in self.rows:
            return
        i=ids[0]
        a,b=self.rows[i]
        if not a or not b or a[2]!=b[2]:
            self.status.set("একই সাইজের দুইটি লোকাল ফাইল আছে এমন সারি বাছুন।")
            return
        self.status.set("বাছাই করা দুইটি ফাইল লোকালেই পড়ছি…")
        self.launch("hash",lambda:(i,file_hash(a,self.stop)==file_hash(b,self.stop)))

    def poll(self):
        try: kind,value,error=self.events.get_nowait()
        except queue.Empty: pass
        else:
            self.pending=None
            if error:
                self.status.set(error)
            elif kind=="lookup":
                for p,tag in value[0]:
                    self.add(p,tag)
                self.status.set(f"{len(self.candidates)}টি প্রার্থী। ইনডেক্স একটি স্ন্যাপশট; বাদ পড়া ফোল্ডার হাতে বাছুন।"
                                +(" ফল সীমিত।" if value[1] else ""))
            elif kind=="compare":
                self.result,notes,rows,totals=value
                self.list.selection_remove(*self.list.selection())
                for i,p in self.candidates.items():
                    if p==self.target:
                        self.list.selection_set(i)
                        self.list.set(i,"type","যাচাই করা Windows লিংক" if self.result else "তুলনা করা হয়েছে")
                self.rows.clear()
                self.table.delete(*self.table.get_children())
                if self.result:
                    self.status.set("যাচাই করা Windows লিংক: দুটো পাথ একই ফোল্ডারে যায়। আলাদা কপি নয়।")
                else:
                    for p,label,a,b in rows:
                        i=self.table.insert("","end",values=(p,label,a[2] if a else "",b[2] if b else ""))
                        self.rows[i]=(a,b)
                    pairs=sum(label==MATCH for _,label,_,_ in rows)
                    diffs=sum(label!=MATCH for _,label,_,_ in rows)
                    cautious=any(protect(p,(),self.protected) for p in (self.source,self.target))
                    summary=(f"বামে {totals[0][0]} ফাইল ({totals[0][1]:,} বাইট), ডানে {totals[1][0]} ফাইল ({totals[1][1]:,} বাইট)। "
                             f"যাচাই ছাড়া মিল {pairs}, পার্থক্য {diffs}। ")
                    msg=("তুলনা অসম্পূর্ণ। "+"; ".join(notes)) if notes else "মার্জের আগে পার্থক্য দেখুন; নাম-সাইজ এক হলেই একই ফাইল নয়।"
                    self.status.set(summary+msg+(" প্রজেক্ট/ব্যাকআপ বা সংরক্ষিত পাথ: সরানোর পরামর্শ নেই।" if cautious else ""))
                self.draw()
            else:
                i,matching=value
                label="হ্যাশ মিলেছে" if matching else "একই সাইজ, হ্যাশ আলাদা"
                self.table.set(i,"state",label)
                self.status.set("শুধু বাছাই করা ফাইলজোড়ার ফল: "+label+"। অন্য সারির তথ্য অপরিবর্তিত।")
            self.state(False)
        self.timer=self.win.after(60,self.poll)

    def close(self):
        self.stop.set()
        self.win.after_cancel(self.timer)
        self.win.destroy()
