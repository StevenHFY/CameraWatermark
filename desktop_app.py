"""Desktop entry point and a noninteractive mode for the packaged photo tool."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
from preview_session import PreviewSession
from output_paths import resolve_output_directory

import watermark as wm


TITLE = "相机水印"


def new_report():
    return {"saved": [], "errors": [], "skipped": [], "warnings": [],
            "output_dirs": [], "summary": {"saved": 0, "errors": 0,
                                            "skipped": 0, "warnings": 0}}


def finish_report(report):
    report["output_dirs"] = sorted({str(Path(item["target"]).parent)
                                    for item in report["saved"]})
    report["summary"] = {key: len(report[key])
                         for key in ("saved", "errors", "skipped", "warnings")}
    return report


def save_report(report, path):
    if path is None:
        return
    destination = Path(path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")


def process_files(photos, settings, output_dir=None, notify=None):
    """Keep one result per source; only the rendering helper writes photographs."""
    report = new_report()
    total = len(photos)
    destination = resolve_output_directory(output_dir) if photos else None
    for index, photo in enumerate(photos, 1):
        source = str(photo)
        try:
            source = str(Path(photo).resolve())
            target, info, warning = wm.process_photo(Path(photo), settings,
                                                     output_dir=destination)
            if target is None:
                report["skipped"].append({"source": source,
                                          "reason": "没有相机或拍摄参数，已跳过。"})
                status = "跳过"
            else:
                report["saved"].append({"source": source, "target": str(Path(target).resolve()),
                                         "camera": info.get("camera", ""),
                                         "lens": info.get("lens", ""),
                                         "exposure": info.get("exposure", "")})
                status = "已完成"
            if warning:
                report["warnings"].append({"source": source, "message": str(warning)})
                if notify:
                    notify("log", "提示 · " + Path(source).name + "\n" + str(warning))
        except Exception as exc:
            report["errors"].append({"source": source, "message": str(exc)})
            status = "失败"
            if notify:
                notify("log", "失败 · " + Path(source).name + "\n" + str(exc))
        else:
            if notify:
                if target is None:
                    notify("log", "跳过 · " + Path(source).name + "\n没有相机或拍摄参数。")
                else:
                    notify("log", "已完成 · " + Path(source).name + "\n" + str(target))
        if notify:
            notify("progress", (index, total, status))
    return finish_report(report)


def batch(args):
    report = new_report()
    try:
        settings = wm.load_settings(args.style)
        if not args.photos:
            raise ValueError("请指定至少一张要处理的照片。")
        report = process_files(args.photos, settings, args.output_dir)
    except Exception as exc:
        report["errors"].append({"source": "", "message": str(exc)})
    finish_report(report)
    try:
        save_report(report, args.report)
    except (OSError, ValueError) as exc:
        report["errors"].append({"source": str(args.report),
                                  "message": "无法保存处理报告：" + str(exc)})
        finish_report(report)
    return 1 if report["errors"] else 0


class DesktopApp:
    """Choosing and browsing never save; only the two save actions write files."""
    def __init__(self, root, args, settings):
        self.root, self.args, self.settings = root, args, settings
        self.session = PreviewSession(settings, output_dir=args.output_dir)
        self.events, self.preview_requests = queue.Queue(), queue.Queue()
        self.photos, self.item_states, self.output_dirs = [], [], []
        self.current_index, self.request_token = -1, 0
        self.prepared = self.preview_pil = self.display_image = None
        self.preview_loading = self.busy = self.closed = self.close_after_work = False
        self.exit_code, self.resize_after = 0, None
        root.title(TITLE)
        scale = max(1., root.winfo_fpixels('1i') / 96.)
        self.px = px = lambda value: round(value * scale)
        width = min(px(1040), max(px(800), root.winfo_screenwidth()-px(60)))
        height = min(px(720), max(px(540), root.winfo_screenheight()-px(90)))
        root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}+{max(0,(root.winfo_screenheight()-height)//2)}")
        root.minsize(min(px(900), width), min(px(620), height))
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.report_callback_exception = self.callback_error
        icon = wm.ROOT / 'assets/app.ico'
        if icon.is_file():
            try: root.iconbitmap(default=str(icon))
            except tk.TclError: pass
        theme = ttk.Style(root)
        if 'vista' in theme.theme_names(): theme.theme_use('vista')
        theme.configure('TLabel', font=('Microsoft YaHei UI', 10))
        theme.configure('TButton', font=('Microsoft YaHei UI', 10), padding=(px(10), px(5)))
        theme.configure('Title.TLabel', font=('Microsoft YaHei UI', 19, 'bold'))
        theme.configure('Muted.TLabel', foreground='#68717a', font=('Microsoft YaHei UI', 9))
        body = ttk.Frame(root, padding=px(18))
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=1)
        ttk.Label(body, text=TITLE, style='Title.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(body, text='选择照片 → 预览水印效果 → 满意后保存', style='Muted.TLabel').grid(row=1, column=0, sticky='w', pady=(px(3),px(12)))
        actions = ttk.Frame(body)
        actions.grid(row=2, column=0, sticky='ew', pady=(0,px(12)))
        self.select_button = ttk.Button(actions, text='选择照片，可多选', command=self.choose)
        self.select_button.pack(side='left')
        self.save_button = ttk.Button(actions, text='保存当前', command=self.save_current, state='disabled')
        self.save_button.pack(side='left', padx=(px(10),0))
        self.save_all_button = ttk.Button(actions, text='保存全部', command=self.save_all, state='disabled')
        self.save_all_button.pack(side='left', padx=(px(8),0))
        self.open_button = ttk.Button(actions, text='打开成片目录', command=self.open_output, state='disabled')
        self.open_button.pack(side='right')
        content = ttk.Frame(body)
        content.grid(row=3, column=0, sticky='nsew')
        content.rowconfigure(0, weight=1)
        content.columnconfigure(1, weight=1)
        sidebar = ttk.Frame(content, width=px(210))
        sidebar.grid(row=0, column=0, sticky='nsew', padx=(0,px(12)))
        sidebar.rowconfigure(1, weight=1)
        sidebar.columnconfigure(0, weight=1)
        ttk.Label(sidebar, text='已选照片', style='Muted.TLabel').grid(row=0, column=0, sticky='w', pady=(0,px(6)))
        self.file_list = tk.Listbox(sidebar, width=27, exportselection=False,
            font=('Microsoft YaHei UI',9), activestyle='none', borderwidth=0,
            highlightthickness=1, highlightbackground='#d6dce1', selectbackground='#dcecf5', selectforeground='#172833')
        self.file_list.grid(row=1,column=0,sticky='nsew')
        scroll = ttk.Scrollbar(sidebar, orient='vertical', command=self.file_list.yview)
        scroll.grid(row=1,column=1,sticky='ns')
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.bind('<<ListboxSelect>>', self.select_item)
        viewer = ttk.Frame(content)
        viewer.grid(row=0,column=1,sticky='nsew')
        viewer.columnconfigure(0,weight=1)
        viewer.rowconfigure(0,weight=1)
        self.canvas = tk.Canvas(viewer, background='#e6eaee', highlightthickness=0)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.canvas.bind('<Configure>', self.schedule_draw)
        nav = ttk.Frame(viewer)
        nav.grid(row=1,column=0,sticky='ew',pady=(px(8),0))
        nav.columnconfigure(1,weight=1)
        self.previous_button = ttk.Button(nav,text='上一张',command=lambda:self.navigate(-1),state='disabled')
        self.previous_button.grid(row=0,column=0)
        self.position = tk.StringVar(value='尚未选择照片')
        ttk.Label(nav,textvariable=self.position,anchor='center').grid(row=0,column=1,sticky='ew',padx=px(8))
        self.next_button = ttk.Button(nav,text='下一张',command=lambda:self.navigate(1),state='disabled')
        self.next_button.grid(row=0,column=2)
        self.details = tk.StringVar(value='完整保留画面；预览按窗口大小缩放。')
        self.details_label = ttk.Label(body,textvariable=self.details,style='Muted.TLabel',wraplength=px(970))
        self.details_label.grid(row=4,column=0,sticky='ew',pady=(px(9),px(6)))
        self.progress = ttk.Progressbar(body,mode='determinate',maximum=1)
        self.progress.grid(row=5,column=0,sticky='ew')
        self.status = tk.StringVar(value='选图后先预览，点击保存才生成成片。')
        ttk.Label(body,textvariable=self.status,wraplength=px(970)).grid(row=6,column=0,sticky='ew',pady=(px(7),px(5)))
        footer = ttk.Frame(body)
        footer.grid(row=7,column=0,sticky='ew')
        footer.columnconfigure(0,weight=1)
        self.output_hint = tk.StringVar(value=(
            '保存目录：'+str(self.session.output_dir) if self.session.output_dir is not None
            else '原照片保留。默认保存到「文档/保存当天日期」。'))
        ttk.Label(footer,textvariable=self.output_hint,style='Muted.TLabel',wraplength=px(780)).grid(row=0,column=0,sticky='ew')
        self.location_button = ttk.Menubutton(footer,text='保存位置')
        location_menu = tk.Menu(self.location_button,tearoff=False)
        location_menu.add_command(label='使用文档/当天日期',command=self.use_default_output)
        location_menu.add_command(label='选择其他目录…',command=self.choose_output)
        self.location_button.configure(menu=location_menu)
        self.location_button.grid(row=0,column=1,padx=(px(8),0))
        threading.Thread(target=self.preview_worker,daemon=True).start()
        root.after(60,self.poll)
        if args.photos: root.after(150,lambda:self.start(args.photos))
        else: root.after(150,self.choose)

    def use_default_output(self):
        if self.busy: return
        self.session.output_dir = None
        self.output_hint.set('原照片保留。默认保存到「文档/保存当天日期」。')

    def choose_output(self):
        if self.busy: return
        selected = filedialog.askdirectory(parent=self.root,title='选择成片保存目录',mustexist=True)
        if selected:
            self.session.output_dir = Path(selected)
            self.output_hint.set('保存目录：'+str(self.session.output_dir))

    def choose(self):
        if self.busy: return
        selected = filedialog.askopenfilenames(parent=self.root,title='选择要预览的照片',
            filetypes=[('照片','*.jpg *.jpeg *.png *.tif *.tiff *.webp'),('所有文件','*.*')])
        if selected: self.start([Path(value) for value in selected])

    def start(self, photos):
        if self.busy or not photos: return
        self.request_token += 1
        self.photos = [Path(value) for value in photos]
        self.item_states = ['待预览'] * len(self.photos)
        self.current_index = -1
        self.prepared = self.preview_pil = None
        self.file_list.delete(0,'end')
        for path in self.photos: self.file_list.insert('end','待预览 · '+path.name)
        self.progress.configure(value=0,maximum=1)
        self.activate_index(0)

    def update_item(self, index, value):
        self.item_states[index] = value
        self.file_list.delete(index)
        self.file_list.insert(index,value+' · '+self.photos[index].name)
        if self.current_index >= 0:
            self.file_list.selection_clear(0,'end')
            self.file_list.selection_set(self.current_index)

    def select_item(self, event=None):
        selected = self.file_list.curselection()
        if selected and not self.busy and selected[0] != self.current_index:
            self.activate_index(selected[0])

    def navigate(self, delta):
        if not self.busy: self.activate_index(self.current_index+delta)

    def activate_index(self,index):
        if self.busy or not 0 <= index < len(self.photos): return
        self.current_index = index
        self.file_list.selection_clear(0,'end')
        self.file_list.selection_set(index)
        self.file_list.see(index)
        self.request_token += 1
        self.prepared = self.preview_pil = self.display_image = None
        self.preview_loading = True
        self.position.set(f'{index+1} / {len(self.photos)}')
        self.details.set(self.photos[index].name)
        self.status.set('正在生成水印预览，尚未保存…')
        self.progress.configure(value=0,maximum=1)
        self.draw_preview()
        self.update_controls()
        self.preview_requests.put((self.request_token,index,self.photos[index]))

    def preview_worker(self):
        while True:
            request = self.preview_requests.get()
            # Keep only the newest queued selection, then finish that request.
            while True:
                try: request = self.preview_requests.get_nowait()
                except queue.Empty: break
            token,index,path = request
            if self.closed: return
            try: self.events.put(('preview',(token,index,self.session.preview(path),None)))
            except Exception as exc: self.events.put(('preview',(token,index,None,str(exc))))

    def update_controls(self):
        ready = bool(self.prepared and self.prepared.get('savable'))
        self.select_button.configure(state='disabled' if self.busy else 'normal')
        self.location_button.configure(state='disabled' if self.busy else 'normal')
        self.file_list.configure(state='disabled' if self.busy else 'normal')
        self.save_button.configure(state='normal' if ready and not self.preview_loading and not self.busy else 'disabled')
        self.save_all_button.configure(state='normal' if self.photos and not self.preview_loading and not self.busy else 'disabled')
        self.previous_button.configure(state='normal' if self.current_index>0 and not self.busy else 'disabled')
        self.next_button.configure(state='normal' if 0<=self.current_index<len(self.photos)-1 and not self.busy else 'disabled')
        self.open_button.configure(state='normal' if self.output_dirs and not self.busy else 'disabled')

    def schedule_draw(self,event=None):
        if self.resize_after is not None: self.root.after_cancel(self.resize_after)
        self.resize_after = self.root.after(50,self.draw_preview)

    def draw_preview(self):
        self.resize_after = None
        if self.closed: return
        width,height = self.canvas.winfo_width(),self.canvas.winfo_height()
        self.canvas.delete('all')
        if self.preview_pil is None:
            self.canvas.create_text(width/2,height/2,text='正在加载预览…' if self.preview_loading else '选择照片后，这里显示水印效果',
                fill='#68717a',font=('Microsoft YaHei UI',12))
            return
        image = self.preview_pil.copy()
        image.thumbnail((max(1,width-self.px(20)),max(1,height-self.px(20))),Image.Resampling.LANCZOS)
        self.display_image = ImageTk.PhotoImage(image,master=self.root)
        self.canvas.create_image(width/2,height/2,image=self.display_image,anchor='center')

    def save_current(self):
        if not self.busy and not self.preview_loading and self.prepared and self.prepared.get('savable'):
            self.begin_save([self.current_index])

    def save_all(self):
        if not self.busy and not self.preview_loading and self.photos:
            self.begin_save(list(range(len(self.photos))))

    def begin_save(self,indices):
        if not indices: return
        try:
            destination = resolve_output_directory(self.session.output_dir)
        except (OSError,ValueError) as exc:
            messagebox.showerror(TITLE,'无法确定保存目录：\n'+str(exc)+'\n请通过「保存位置」选择其他目录。',parent=self.root)
            return
        self.output_hint.set('保存目录：'+str(destination))
        self.busy = True
        self.progress.configure(maximum=len(indices),value=0)
        self.status.set(f'正在保存 0 / {len(indices)} 张…')
        self.update_controls()
        current_index = self.current_index
        current_state = self.prepared.get('state') if self.prepared else None
        snapshots = [(index,self.photos[index],current_state if index==current_index else None) for index in indices]
        threading.Thread(target=self.save_worker,args=(snapshots,destination),daemon=True).start()

    def save_worker(self,snapshots,output_dir):
        report = new_report()
        for count,(index,path,state) in enumerate(snapshots,1):
            source = str(path.resolve())
            try:
                target,info,warning = self.session.save(path,state=state,output_dir=output_dir)
                if target is None:
                    report['skipped'].append({'source':source,'reason':'没有相机或拍摄参数。'})
                    label = '无法保存'
                else:
                    report['saved'].append({'source':source,'target':str(Path(target).resolve()),
                        'camera':info.get('camera',''),'lens':info.get('lens',''),'exposure':info.get('exposure','')})
                    label = '已保存'
                if warning: report['warnings'].append({'source':source,'message':str(warning)})
            except Exception as exc:
                report['errors'].append({'source':source,'message':str(exc)})
                label = '保存失败'
            self.events.put(('saved_item',(index,label,count,len(snapshots))))
        finish_report(report)
        try: save_report(report,self.args.report)
        except (OSError,ValueError) as exc:
            report['errors'].append({'source':str(self.args.report),'message':'无法保存处理报告：'+str(exc)})
            finish_report(report)
        self.events.put(('saved_done',report))

    def poll(self):
        if self.closed: return
        try:
            while True:
                kind,payload = self.events.get_nowait()
                if kind == 'preview':
                    token,index,prepared,error = payload
                    if token!=self.request_token or index!=self.current_index: continue
                    self.preview_loading = False
                    self.prepared = prepared
                    self.preview_pil = prepared.get('image') if prepared else None
                    if error:
                        self.update_item(index,'无法预览')
                        self.details.set(self.photos[index].name)
                        self.status.set('无法预览这张照片：'+error)
                    else:
                        savable = prepared.get('savable',False)
                        if self.item_states[index]!='已保存': self.update_item(index,'可保存' if savable else '无法预览')
                        info = prepared.get('info',{})
                        self.details.set(' · '.join([self.photos[index].name]+[info[key] for key in ('camera','lens','exposure') if info.get(key)]))
                        self.status.set('预览已就绪，满意后点击「保存当前」或「保存全部」。' if savable else '没有相机或拍摄参数，无法添加水印。')
                        if prepared.get('warning'): self.status.set(self.status.get()+' '+str(prepared['warning']))
                    self.progress.configure(value=1,maximum=1)
                    self.draw_preview()
                    self.update_controls()
                elif kind == 'saved_item':
                    index,label,count,total = payload
                    self.update_item(index,label)
                    self.progress.configure(value=count)
                    self.status.set(f'正在保存 {count} / {total} 张…')
                elif kind == 'saved_done':
                    self.busy = False
                    self.output_dirs = sorted(set(self.output_dirs+payload['output_dirs']))
                    counts = payload['summary']
                    self.exit_code = int(bool(counts['errors']))
                    result = f"已保存 {counts['saved']} 张"
                    if counts['skipped']: result += f"，跳过 {counts['skipped']} 张"
                    if counts['errors']: result += f"，失败 {counts['errors']} 张"
                    self.status.set(result+'。原照片未改动。')
                    messages = [item['message'] for item in payload['errors']]+[item['message'] for item in payload['warnings']]
                    if messages: self.details.set('；'.join(messages)[:700])
                    if counts['errors']: self.status.set(self.status.get()+' 如保存目录不可用，可通过「保存位置」更换后重试。')
                    self.update_controls()
                    if self.close_after_work:
                        self.closed=True
                        self.root.destroy()
                        return
        except queue.Empty: pass
        self.root.after(60,self.poll)

    def open_output(self):
        if not self.output_dirs: return
        if len(self.output_dirs)==1:
            self.open_directory(self.output_dirs[0])
            return
        menu = tk.Menu(self.root,tearoff=False)
        for folder in self.output_dirs:
            menu.add_command(label=folder,command=lambda selected=folder:self.open_directory(selected))
        try: menu.tk_popup(self.open_button.winfo_rootx(),self.open_button.winfo_rooty()+self.open_button.winfo_height())
        finally: menu.grab_release()

    def open_directory(self,folder):
        try: os.startfile(folder)
        except OSError as exc: messagebox.showerror(TITLE,'无法打开成片目录：\n'+str(exc),parent=self.root)

    def close(self):
        if self.busy:
            self.close_after_work=True
            self.status.set('正在完成保存，完成后自动关闭。')
        else:
            self.closed=True
            self.root.destroy()

    def callback_error(self,exc_type,value,traceback):
        messagebox.showerror(TITLE,'操作未完成：\n'+str(value),parent=self.root)


def enable_dpi():
    if os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="相机白边水印")
    parser.add_argument("photos", nargs="*", type=Path)
    parser.add_argument("--batch", action="store_true", help="不显示窗口，处理指定照片")
    parser.add_argument("--report", type=Path, help="将处理结果保存为 JSON")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--style", choices=wm.STYLES)
    args = parser.parse_args(argv)
    if args.batch:
        return batch(args)
    try:
        settings = wm.load_settings(args.style)
        enable_dpi()
        root = tk.Tk()
        app = DesktopApp(root, args, settings)
        root.mainloop()
        return app.exit_code
    except Exception as exc:
        report = new_report()
        report["errors"].append({"source": "", "message": str(exc)})
        finish_report(report)
        try:
            save_report(report, args.report)
        except (OSError, ValueError):
            pass
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, "无法启动相机水印：\n" + str(exc), TITLE, 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
