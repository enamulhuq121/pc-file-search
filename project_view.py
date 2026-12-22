"""Local, explicit project-to-folder catalog. Never alters mapped folders."""
import json
import ntpath
import os
import tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

SEEDS = {}


def folder_key(path):
    return ntpath.normcase(ntpath.normpath(path))


def project_names(projects, query):
    query = query.strip().casefold()
    return sorted((n for n in projects if query in n.casefold()), key=str.casefold)


def folder_rows(paths, query):
    query = query.strip().casefold()
    rows = {}
    for path in paths:
        name = ntpath.basename(ntpath.normpath(path)) or path
        if query in path.casefold() or query in name.casefold():
            rows.setdefault(folder_key(path), (name, path))
    return sorted(rows.values(), key=lambda row: (row[0].casefold(), folder_key(row[1])))


def load_catalog(path):
    try:
        projects = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {name: list(folders) for name, folders in SEEDS.items()}
    if not isinstance(projects, dict) or any(
        not name.strip() or not isinstance(folders, list)
        or any(not isinstance(p, str) or not ntpath.isabs(p) for p in folders)
        for name, folders in projects.items()
    ):
        raise ValueError("Invalid project catalog")
    return projects


def save_catalog(path, projects):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False, suffix=".tmp") as out:
        temp = Path(out.name)
        try:
            json.dump(projects, out, ensure_ascii=False, indent=2)
            out.write("\n")
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class ProjectView:
    def __init__(self, parent, catalog, show_files):
        self.catalog, self.show_files = catalog, show_files
        self.projects = load_catalog(catalog)
        self.win = win = tk.Toplevel(parent)
        win.title("প্রজেক্ট অনুযায়ী ফোল্ডার")
        win.geometry("840x570")
        win.minsize(560, 420)
        self.active = None
        self.q = tk.StringVar(win)
        self.fq = tk.StringVar(win)
        self.caption = tk.StringVar(win)
        box = ttk.Frame(win, padding=12)
        box.pack(fill="both", expand=True)
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="প্রজেক্ট খুঁজুন").pack(side="left")
        entry = ttk.Entry(top, textvariable=self.q)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="নতুন প্রজেক্ট", command=self.add_project).pack(side="left")
        upper = ttk.Frame(box)
        upper.pack(fill="both", expand=True)
        self.project_list = tk.Listbox(upper, height=7, exportselection=False)
        sb = ttk.Scrollbar(upper, command=self.project_list.yview)
        self.project_list.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.project_list.pack(fill="both", expand=True)
        self.project_list.bind("<<ListboxSelect>>", self.pick_project)
        ttk.Label(box, textvariable=self.caption).pack(anchor="w", pady=(10, 4))
        tools = ttk.Frame(box)
        tools.pack(fill="x", pady=(0, 6))
        ttk.Label(tools, text="এই প্রজেক্টের ফোল্ডার খুঁজুন").pack(side="left")
        ttk.Entry(tools, textvariable=self.fq).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(tools, text="ফোল্ডার যুক্ত করুন", command=self.add_folder).pack(side="left")
        lower = ttk.Frame(box)
        lower.pack(fill="both", expand=True)
        self.folder_list = ttk.Treeview(lower, columns=("name", "path"), show="headings",
                                        selectmode="browse", height=7)
        self.folder_list.heading("name", text="ফোল্ডারের নাম")
        self.folder_list.heading("path", text="পুরো পাথ")
        self.folder_list.column("name", width=175, minwidth=90, stretch=False)
        self.folder_list.column("path", width=475, minwidth=180)
        y = ttk.Scrollbar(lower, command=self.folder_list.yview)
        x = ttk.Scrollbar(lower, orient="horizontal", command=self.folder_list.xview)
        self.folder_list.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        y.pack(side="right", fill="y")
        x.pack(side="bottom", fill="x")
        self.folder_list.pack(fill="both", expand=True)
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(6, 0))
        self.open_button = ttk.Button(bar, text="ভেতরের ফাইল", command=self.open_files)
        self.open_button.pack(side="left")
        ttk.Button(bar, text="পাথ কপি", command=self.copy_path).pack(side="left", padx=6)
        ttk.Button(bar, text="তালিকা থেকে সরান", command=self.unlink_folder).pack(side="right")
        self.folder_list.bind("<Double-1>", self.double_click)
        self.folder_list.bind("<Return>", lambda _: self.open_files())
        self.q.trace_add("write", lambda *_: self.refresh_projects())
        self.fq.trace_add("write", lambda *_: self.refresh_folders())
        self.refresh_projects()
        entry.focus_set()

    def refresh_projects(self):
        names = project_names(self.projects, self.q.get())
        self.project_list.delete(0, "end")
        for name in names:
            self.project_list.insert("end", name)
        if self.active in names:
            idx = names.index(self.active)
            self.project_list.selection_set(idx)
            self.project_list.see(idx)
        elif len(names) == 1:
            self.active = names[0]
            self.project_list.selection_set(0)
        else:
            self.active = None
        self.refresh_folders()

    def pick_project(self, _=None):
        picked = self.project_list.curselection()
        if picked:
            name = self.project_list.get(picked[0])
            if name != self.active:
                self.active = name
                self.fq.set("")
            self.refresh_folders()

    def refresh_folders(self):
        self.folder_list.delete(*self.folder_list.get_children())
        paths = self.projects.get(self.active, [])
        rows = folder_rows(paths, self.fq.get())
        for row in rows:
            self.folder_list.insert("", "end", values=row)
        self.caption.set(f"{self.active}: {len(rows)}/{len(paths)}টি ফোল্ডার"
                         if self.active else "ওপরের তালিকা থেকে একটি প্রজেক্ট বাছুন।")

    def selected_path(self):
        picked = self.folder_list.selection()
        return str(self.folder_list.item(picked[0], "values")[1]) if picked else None

    def double_click(self, event):
        if self.folder_list.identify_row(event.y):
            self.open_files()

    def open_files(self):
        path = self.selected_path()
        if path:
            self.show_files(path)

    def copy_path(self):
        path = self.selected_path()
        if path:
            self.win.clipboard_clear()
            self.win.clipboard_append(path)

    def commit(self, projects):
        try:
            save_catalog(self.catalog, projects)
        except OSError as exc:
            messagebox.showerror("তালিকা সেভ হয়নি", str(exc), parent=self.win)
            return False
        self.projects = projects
        return True

    def add_project(self):
        name = simpledialog.askstring("নতুন প্রজেক্ট", "প্রজেক্টের নাম:", parent=self.win)
        if not name or not name.strip():
            return
        name = name.strip()
        existing = next((n for n in self.projects if n.casefold() == name.casefold()), None)
        if existing or self.commit({**self.projects, name: []}):
            self.active = existing or name
            self.q.set("")
            self.fq.set("")
            self.refresh_projects()

    def add_folder(self):
        if not self.active:
            messagebox.showinfo("প্রজেক্ট বাছুন", "আগে একটি প্রজেক্ট বাছুন।", parent=self.win)
            return
        path = filedialog.askdirectory(parent=self.win, mustexist=True)
        if not path:
            return
        path = ntpath.normpath(path)
        current = self.projects[self.active]
        if not any(folder_key(p) == folder_key(path) for p in current):
            if self.commit({**self.projects, self.active: [*current, path]}):
                self.fq.set("")
                self.refresh_folders()

    def unlink_folder(self):
        path = self.selected_path()
        if not self.active or not path:
            return
        if messagebox.askyesno("শুধু তালিকা থেকে সরান",
                               "শুধু এই প্রজেক্টের তালিকা থেকে সরাবেন? আসল ফোল্ডার অপরিবর্তিত থাকবে।",
                               parent=self.win):
            paths = [p for p in self.projects[self.active] if folder_key(p) != folder_key(path)]
            if self.commit({**self.projects, self.active: paths}):
                self.refresh_folders()
