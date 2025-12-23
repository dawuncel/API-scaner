import tkinter as tk
from tkinter import ttk, messagebox
import threading
import re
import json
import os
from collections import Counter
import asyncio
import nltk
import requests
from bs4 import BeautifulSoup
from nltk.corpus import stopwords
from telethon import TelegramClient
from googleapiclient.discovery import build
from datetime import datetime

CONFIG_FILE = "config.json"

# --- ИНИЦИАЛИЗАЦИЯ ---
try:
    nltk.data.find('corpora/stopwords')
except:
    nltk.download("stopwords")

STOP_WORDS = set(stopwords.words("russian")) | {
    "это", "как", "так", "вот", "еще", "уже", "ну", "да", "нет", "типа", "короче", "вообще", "очень"
}
BAD_ROOTS = ["бля", "хер", "ху", "пиз", "еб", "сука", "мраз"]

def load_config():
    if not os.path.exists(CONFIG_FILE):
        default = {"api_id": "", "api_hash": "", "youtube_api": ""}
        with open(CONFIG_FILE, "w") as f: json.dump(default, f, indent=4)
        return default
    with open(CONFIG_FILE, "r") as f: return json.load(f)

# Теперь сохраняем только апишки (если нужно обновить через код), 
# но в данной версии мы просто читаем их
def get_api_keys():
    cfg = load_config()
    return cfg.get("api_id"), cfg.get("api_hash"), cfg.get("youtube_api")

def clean_text(text):
    text = re.sub(r"http\S+|[^а-яa-z ]", " ", text.lower())
    return [w for w in text.split() if len(w)>2 and w not in STOP_WORDS and not any(r in w for r in BAD_ROOTS)]

# --- ПАРСЕРЫ ---

class SiteFetcher:
    def __init__(self, urls, log_cb):
        self.urls = [u.strip() for u in urls.split(',') if u.strip()]
        self.log = log_cb

    def fetch(self):
        source_stats = {}
        for url in self.urls:
            try:
                self.log(f"🌐 SITE: Загрузка {url}...")
                res = requests.get(url, timeout=10)
                soup = BeautifulSoup(res.text, 'html.parser')
                raw_text = " ".join([e.get_text() for e in soup.find_all(['a', 'h1', 'h2', 'h3', 'p'])])
                source_stats[f"Сайт: {url}"] = clean_text(raw_text)
            except Exception as e: self.log(f"❌ SITE Ошибка {url}: {e}")
        return source_stats

class YouTubeFetcher:
    def __init__(self, api_key, links, log_cb):
        self.api_key, self.links, self.log = api_key, links, log_cb

    def fetch(self):
        stats = {}
        if not self.api_key: return stats
        try:
            yt = build("youtube", "v3", developerKey=self.api_key)
            for link in self.links:
                v_id = re.search(r"(?:v=|\/)([0-9A-Za-z_-]{11})", link)
                v_id = v_id.group(1) if v_id else link.strip()
                self.log(f"🔄 YT: Комменты {v_id}...")
                try:
                    res = yt.commentThreads().list(part="snippet", videoId=v_id, maxResults=100).execute()
                    comments = [i['snippet']['topLevelComment']['snippet']['textDisplay'] for i in res.get('items', [])]
                    stats[f"YouTube: {v_id}"] = clean_text(" ".join(comments))
                except Exception as e: self.log(f"❌ YT Ошибка {v_id}: {e}")
            return stats
        except Exception as e: self.log(f"❌ YT Крит: {e}"); return stats

class TelegramFetcher:
    def __init__(self, api_id, api_hash, channels, log_cb):
        self.api_id, self.api_hash, self.channels, self.log = api_id, api_hash, channels, log_cb

    async def _fetch(self):
        stats = {}
        async with TelegramClient("anon_session", self.api_id, self.api_hash) as client:
            for ch in self.channels:
                try:
                    self.log(f"🔄 TG: Чат {ch}...")
                    msgs = [m.text async for m in client.iter_messages(ch.strip(), limit=300) if m.text]
                    stats[f"TG: {ch}"] = clean_text(" ".join(msgs))
                except Exception as e: self.log(f"❌ TG Ошибка {ch}: {e}")
        return stats

    def run(self):
        if not self.api_id: return {}
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
        return loop.run_until_complete(self._fetch())

# --- ЛОГИКА И ОТЧЕТ ---

def log(m): root.after(0, lambda: (log_box.insert(tk.END, m+"\n"), log_box.see(tk.END)))

def save_report_to_file(report_text):
    filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(report_text)
    return filename

def start_analysis():
    def run():
        try:
            root.after(0, lambda: btn.config(state="disabled"))
            log_box.delete(1.0, tk.END)
            progress.start()
            
            api_id, api_hash, yt_key = get_api_keys()
            tg_val, yt_val, st_val = tg_entry.get(), yt_entry.get(), st_entry.get()

            all_stats = {}
            if st_val: all_stats.update(SiteFetcher(st_val, log).fetch())
            if yt_val and yt_key:
                all_stats.update(YouTubeFetcher(yt_key, [l.strip() for l in yt_val.split(',')], log).fetch())
            if tg_val and api_id:
                all_stats.update(TelegramFetcher(int(api_id), api_hash, [l.strip() for l in tg_val.split(',')], log).run())

            if not all_stats:
                log("⚠️ Данные не собраны."); return

            # Формируем текст отчета
            report = []
            report.append("="*50)
            report.append(f"ОТЧЕТ АНАЛИЗА ОТ {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
            report.append("="*50 + "\n")
            
            report.append("📍 СТАТИСТИКА ПО ИСТОЧНИКАМ (ТОП-5):")
            global_words = []
            for src, words in all_stats.items():
                global_words.extend(words)
                top_5 = Counter(words).most_common(5)
                res_str = f"🔹 {src}: " + ", ".join([f"{w}({c})" for w, c in top_5])
                report.append(res_str)
            
            report.append("\n" + "="*50)
            report.append("🏆 ОБЩИЙ ТОП-50 СЛОВ:")
            report.append("="*50)
            for w, c in Counter(global_words).most_common(50):
                report.append(f"{w:<20} {c}")

            full_report_text = "\n".join(report)
            log("\n" + full_report_text)
            
            fname = save_report_to_file(full_report_text)
            log(f"\n💾 Отчет сохранен в файл: {fname}")
            messagebox.showinfo("Готово", f"Анализ завершен!\nОтчет: {fname}")

        except Exception as e: log(f"⛔ Ошибка: {e}")
        finally:
            progress.stop()
            root.after(0, lambda: btn.config(state="normal"))

    threading.Thread(target=run, daemon=True).start()

# --- GUI ---
root = tk.Tk()
root.title("Source Analyzer & Reporter")
root.geometry("800x850")

# Поля теперь всегда пустые при старте (кроме примера в Kun.uz по желанию)
for title, color, var_name in [
    (" TELEGRAM (Введите ссылки через запятую) ", "blue", "tg"),
    (" YOUTUBE (Введите ссылки через запятую) ", "red", "yt"),
    (" SITE (Введите URL через запятую) ", "green", "st")
]:
    frame = tk.LabelFrame(root, text=title, fg=color)
    frame.pack(fill="x", padx=10, pady=5)
    entry = tk.Entry(frame, width=80)
    entry.pack(padx=10, pady=10)
    if var_name == "tg": tg_entry = entry
    elif var_name == "yt": yt_entry = entry
    else: 
        st_entry = entry
        st_entry.insert(0, "https://kun.uz/ru")

btn = tk.Button(root, text="ЗАПУСТИТЬ И СОХРАНИТЬ ОТЧЕТ", command=start_analysis, font=("Arial", 10, "bold"), height=2, bg="#e8f0fe")
btn.pack(pady=10, fill="x", padx=50)

progress = ttk.Progressbar(root, mode="indeterminate"); progress.pack(fill="x", padx=10)
log_box = tk.Text(root, height=25, font=("Consolas", 10), bg="#1e1e1e", fg="#ffffff")
log_box.pack(fill="both", expand=True, padx=10, pady=10)

tk.Label(root, text="Конфиг (только API): config.json | Отчеты: report_*.txt", fg="grey").pack()

root.mainloop()