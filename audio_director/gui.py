"""Desktop UI. No external language model or manual audio editing required."""
import asyncio
import json
from pathlib import Path
import queue
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .credits import Ledger
from .diagnostics import explain_exception
from .mcp_client import connect
from .produce import acquire, read_plan, render_plan
from .mix import load_assets


class App:
    def __init__(self, root):
        self.root = root
        root.title("GameBlamer Audio Director")
        root.geometry("860x650")
        root.minsize(720, 580)
        ttk.Style(root).theme_use("clam")
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="GameBlamer Audio Director", font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Hörspielproduktion · ElevenCreative MCP · Stereo WAV / MP3").pack(anchor="w", pady=(0, 15))
        self.plans = []
        self.plan_names = tk.StringVar(value="Keine Produktionsdatei ausgewählt")
        self.output = tk.StringVar(value=str(Path.home() / "GameBlamer-Audio" / "output"))
        self.cache = tk.StringVar(value=str(Path.home() / "GameBlamer-Audio" / "cache" / "pilot"))
        self.budget = tk.StringVar(value="3000")
        self.manifest = tk.StringVar()
        fields = ttk.Frame(frame)
        fields.pack(fill="x")
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text="Produktionsplan (JSON)").grid(row=0, column=0, sticky="w", pady=6)
        ttk.Label(fields, textvariable=self.plan_names, wraplength=420).grid(row=0,column=1,sticky="w")
        ttk.Button(fields, text="Pläne auswählen", command=self.choose_plans).grid(row=0,column=2,padx=6)
        self.field(fields, 1, "Ausgabeordner", self.output, lambda: self.directory(self.output))
        self.field(fields, 2, "Audio-Cache", self.cache, lambda: self.directory(self.cache))
        self.field(fields, 3, "Max. Credits", self.budget, None)
        self.field(fields, 4, "Lokale Audios (optional)", self.manifest, self.choose_manifest)
        ttk.Label(frame, text="Erst wird der Preis ermittelt. Erst nach Freigabe werden fehlende Audios generiert.").pack(anchor="w", pady=(10,4))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=8)
        self.start = ttk.Button(buttons, text="Kosten prüfen & produzieren", command=self.launch)
        self.start.pack(side="left")
        self.test = ttk.Button(buttons, text="Verbindung testen", command=self.test_connection)
        self.test.pack(side="left", padx=8)
        self.stop = ttk.Button(buttons, text="Stoppen", command=self.cancel, state="disabled")
        self.stop.pack(side="left", padx=8)
        ttk.Button(buttons, text="Regieauftrag für ChatGPT", command=self.copy_prompt).pack(side="right")
        self.progress = ttk.Progressbar(frame, mode="indeterminate")
        self.progress.pack(fill="x", pady=5)
        self.logbox = tk.Text(frame, height=12, wrap="word", bg="#111827", fg="#e5e7eb",
                              insertbackground="#ffffff", font=("Consolas", 10), state="disabled")
        self.logbox.pack(fill="both", expand=True)
        self.messages = queue.Queue()
        self.cancelled = threading.Event()
        self.busy = False
        root.after(100, self.drain)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def field(self, frame, row, name, variable, browse):
        ttk.Label(frame, text=name).grid(row=row, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=variable).grid(row=row,column=1,sticky="ew",padx=6)
        if browse:
            ttk.Button(frame,text="Auswählen",command=browse).grid(row=row,column=2,padx=6)

    def directory(self, variable):
        path = filedialog.askdirectory()
        if path:
            variable.set(path)

    def choose_plans(self):
        names = filedialog.askopenfilenames(filetypes=[("Produktionspläne","*.json")])
        if names:
            self.plans = list(names)
            self.plan_names.set("; ".join(Path(n).name for n in names))

    def choose_manifest(self):
        name = filedialog.askopenfilename(filetypes=[("Asset-Manifest","*.json")])
        if name:
            self.manifest.set(name)

    def copy_prompt(self):
        base = Path(__file__).resolve().parents[1]
        prompt = (
            "Adaptiere den in diesem Chat hochgeladenen Roman kapitelweise als cineastisches "
            "Hörspiel. Erstelle je Kapitel einen JSON-Produktionsplan. Keine Storyänderungen, "
            "feste Sprecher, in jeder Szene handlungssynchrone Geräusche, Atmosphären und "
            "bei Bedarf Musik. Sprecherstimmen aus bestätigten ElevenLabs-Voice-IDs verwenden. "
            "Wenn IDs fehlen, erst Casting durchführen. Keine Audios generieren. "
            "Speichere die Pläne als private Dateien. Nutze das Format:\n\n"
            + (base / "docs" / "production-format.md").read_text(encoding="utf-8")
            + "\nBeispiel:\n" + (base / "examples" / "plan.json").read_text(encoding="utf-8")
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(prompt)
        messagebox.showinfo("Regieauftrag kopiert", "Füge den Auftrag zusammen mit dem Roman in ChatGPT ein. Lade die erzeugten JSON-Pläne hier.")

    def log(self, text):
        self.messages.put(("log", str(text)))

    def approve(self, credits):
        event, reply = threading.Event(), []
        self.messages.put(("approve", credits, event, reply))
        event.wait()
        return reply[0]

    def cancel(self):
        self.cancelled.set()
        self.log("Stopp angefordert. Eine laufende Generierung wird nicht erneut ausgelöst.")

    def close(self):
        if self.busy:
            messagebox.showinfo("Produktion läuft", "Bitte zuerst stoppen und auf den aktuellen Arbeitsschritt warten.")
        else:
            self.root.destroy()

    def test_connection(self):
        if self.busy:
            return
        self.busy = True
        self.start.configure(state="disabled")
        self.test.configure(state="disabled")
        self.progress.start(12)
        def worker():
            try:
                async def run():
                    async with connect(self.log):
                        self.log("Verbindung erfolgreich. Keine Generierung gestartet; 0 Credits.")
                asyncio.run(run())
            except BaseException as exc:
                for detail in explain_exception(exc):
                    self.log("Verbindungsfehler: " + detail)
            finally:
                self.messages.put(("done",))
        threading.Thread(target=worker, daemon=True).start()

    def launch(self):
        if self.busy:
            return
        if not self.plans:
            messagebox.showerror("Produktionsplan fehlt", "Bitte eine JSON-Produktionsdatei auswählen.")
            return
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            messagebox.showerror("FFmpeg fehlt", "FFmpeg und FFprobe müssen im PATH verfügbar sein. Siehe Startanleitung.")
            return
        if not self.output.get().strip() or not self.cache.get().strip():
            messagebox.showerror("Ordner fehlen","Bitte Ausgabe und Cache angeben.")
            return
        files = list(self.plans)
        if len(set(Path(p).stem.lower() for p in files)) != len(files):
            messagebox.showerror("Doppelte Kapiteldateien", "Verwende eindeutige Dateinamen.")
            return
        args = (files, self.output.get(), self.cache.get(), self.budget.get(), self.manifest.get())
        self.cancelled.clear()
        self.busy = True
        self.start.configure(state="disabled")
        self.test.configure(state="disabled")
        self.stop.configure(state="normal")
        self.progress.start(12)
        threading.Thread(target=self.worker, args=args, daemon=True).start()

    def worker(self, files, output, cache, budget, manifest):
        try:
            plans = [(Path(p), read_plan(p)) for p in files]
            if manifest:
                if len(plans) != 1:
                    raise ValueError("Lokales Asset-Manifest ist nur für ein Kapitel möglich.")
                path, plan = plans[0]
                render_plan(plan, {k: str(v) for k,v in load_assets(manifest).items()},
                            Path(output)/path.stem, self.log)
            else:
                async def run():
                    with Ledger(cache, budget) as ledger:
                        self.log(f"Restbudget: {ledger.status()['available_milli']/1000:.3f} Credits.")
                        async with connect(self.log) as provider:
                            for path, plan in plans:
                                if self.cancelled.is_set():
                                    break
                                self.log(f"Kapitel: {path.name}")
                                assets = await acquire(plan, ledger, provider, approve=self.approve,
                                                       log=self.log, cancelled=self.cancelled.is_set)
                                if self.cancelled.is_set():
                                    break
                                render_plan(plan, assets, Path(output)/path.stem, self.log)
                asyncio.run(run())
            self.log("Produktion beendet." if not self.cancelled.is_set() else "Produktion angehalten.")
        except BaseException as exc:
            for detail in explain_exception(exc):
                self.log("Gestoppt: " + detail)
        finally:
            self.messages.put(("done",))

    def drain(self):
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if item[0] == "log":
                self.logbox.configure(state="normal")
                self.logbox.insert("end", item[1] + "\n")
                self.logbox.see("end")
                self.logbox.configure(state="disabled")
            elif item[0] == "approve":
                _, credits, event, reply = item
                allow = not self.cancelled.is_set() and messagebox.askyesno(
                    "Credit-Freigabe", f"Neue Generierungen kosten laut ElevenCreative {credits:.3f} Credits. Starten?\n"
                    "Der tatsächliche Betrag wird anschließend verbucht.")
                reply.append(allow)
                event.set()
            else:
                self.busy = False
                self.start.configure(state="normal")
                self.test.configure(state="normal")
                self.stop.configure(state="disabled")
                self.progress.stop()
        self.root.after(100, self.drain)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
