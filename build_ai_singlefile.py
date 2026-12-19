# -*- coding: utf-8 -*-
"""همه فایل‌های متنی پروژه را به یک فایل مارک‌داون واحد (llms-full style) تبدیل می‌کند.
بهترین قالب برای خواندن سریع مدل زبانی: Markdown تک‌فایل با فهرست، متادیتای هر سند،
حذف تکراری دقیق (SHA-256 روی متن نرمال‌شده) و جداکننده‌های روشن بین اسناد.
PDFها با PyMuPDF، HTML با BeautifulSoup، ZIPها باز و استخراج می‌شوند.
فایل‌های باینری/تصویری/DXF/ZIP خام در فهرست با مسیرشان ثبت می‌شوند ولی متنشان وارد نمی‌شود."""
import hashlib, html, os, re, sys, zipfile, io
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'COZY_ALL_TEXT_FOR_AI.md'
INDEX_OUT = ROOT / 'COZY_ALL_TEXT_INDEX.md'

TEXT_EXTS = {'.md', '.txt', '.csv', '.json', '.xml', '.py', '.dat', '.avl', '.mass', '.foiley', '.html', '.htm'}
SKIP_DIRS = {'__pycache__', '.venv', 'node_modules', '.git'}

def norm(t: str) -> str:
    t = t.replace('\r\n', '\n').replace('\r', '\n')
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()

def sha(t: str) -> str:
    return hashlib.sha256(norm(t).encode('utf-8', 'ignore')).hexdigest()[:16]

def pdf_text(p: Path) -> str:
    import fitz
    try:
        d = fitz.open(p)
        parts = []
        for i, page in enumerate(d):
            parts.append(f'\n--- صفحه {i+1} ---\n' + (page.get_text() or ''))
        return ''.join(parts)
    except Exception as e:
        return f'[خطا در استخراج PDF: {e}]'

def html_text(p: Path) -> str:
    from bs4 import BeautifulSoup
    try:
        raw = p.read_bytes().decode('utf-8', 'ignore')
        soup = BeautifulSoup(raw, 'html.parser')
        for t in soup(['script', 'style']):
            t.decompose()
        txt = soup.get_text('\n')
        txt = re.sub(r'\n{3,}', '\n\n', txt)
        return txt
    except Exception as e:
        return f'[خطا در استخراج HTML: {e}]'

def main():
    files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            if p.resolve() in (OUT.resolve(), INDEX_OUT.resolve()):
                continue
            files.append(p)
    files.sort(key=lambda p: str(p.relative_to(ROOT)).lower())

    docs = []          # (rel, kind, text, nbytes, pages?)
    binary_entries = []
    seen = {}          # sha -> rel (اولین مورد)
    dups = []
    zip_texts = []     # محتوای متنی داخل ZIPها

    for p in files:
        rel = str(p.relative_to(ROOT)).replace('\\', '/')
        ext = p.suffix.lower()
        try:
            size = p.stat().st_size
        except Exception:
            size = 0
        if ext == '.zip':
            try:
                z = zipfile.ZipFile(p)
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    iext = Path(info.filename).suffix.lower()
                    if iext in ('.pdf', '.txt', '.md', '.html', '.htm', '.dxf'):
                        data = z.read(info.filename)
                        entry_rel = f'{rel}::{info.filename}'
                        if iext == '.pdf':
                            tmp = io.BytesIO(data)
                            import fitz
                            try:
                                d = fitz.open(stream=tmp, filetype='pdf')
                                txt = ''.join(f'\n--- صفحه {i+1} ---\n' + (pg.get_text() or '') for i, pg in enumerate(d))
                            except Exception as e:
                                txt = f'[خطا: {e}]'
                        elif iext in ('.html', '.htm'):
                            from bs4 import BeautifulSoup
                            soup = BeautifulSoup(data.decode('utf-8', 'ignore'), 'html.parser')
                            for t in soup(['script', 'style']):
                                t.decompose()
                            txt = re.sub(r'\n{3,}', '\n\n', soup.get_text('\n'))
                        else:
                            txt = data.decode('utf-8', 'ignore')
                        zip_texts.append((entry_rel, iext, txt, len(data)))
            except Exception as e:
                binary_entries.append((rel, f'ZIP خطا: {e}'))
            binary_entries.append((rel, f'آرشیو ZIP — محتوای متنی‌اش در بخش ZIPها آمده'))
            continue
        if ext == '.pdf':
            txt = pdf_text(p)
            kind = 'PDF'
        elif ext in ('.html', '.htm'):
            txt = html_text(p)
            kind = 'HTML'
        elif ext in TEXT_EXTS:
            try:
                txt = p.read_text(encoding='utf-8', errors='ignore')
            except Exception:
                txt = p.read_bytes().decode('utf-8', 'ignore')
            kind = ext.lstrip('.').upper()
        else:
            binary_entries.append((rel, f'باینری/تصویر/داده ({ext}) — متن ندارد'))
            continue
        txt = norm(txt)
        if not txt:
            binary_entries.append((rel, 'متنی ولی خالی'))
            continue
        h = sha(txt)
        if h in seen:
            dups.append((rel, seen[h]))
            continue
        seen[h] = rel
        docs.append((rel, kind, txt, size))

    # ZIPهای متنی را هم با حذف تکراری اضافه کن
    zip_docs = []
    for rel, iext, txt, nbytes in zip_texts:
        txt = norm(txt)
        if not txt:
            continue
        h = sha(txt)
        if h in seen:
            dups.append((rel, seen[h]))
            continue
        seen[h] = rel
        zip_docs.append((rel, ('PDF-in-ZIP' if iext == '.pdf' else iext.lstrip('.').upper() + '-in-ZIP'), txt, nbytes))

    all_docs = docs + zip_docs
    total_chars = sum(len(t) for _, _, t, _ in all_docs)

    # ---------- نوشتن فایل واحد ----------
    # خودِ فایل خروجی و فایل فهرست را هرگز اسکن نکن (جلوگیری از تکثیر)
    OUT.write_text("", encoding="utf-8")
    INDEX_OUT.write_text("", encoding="utf-8")
    with OUT.open('w', encoding='utf-8') as f:
        f.write('# COZY Mark IV — همه متون پروژه در یک فایل (برای خواندن سریع هوش مصنوعی)\n\n')
        f.write('> این فایل با اسکریپت `build_ai_singlefile.py` از همه فایل‌های متنی، PDF و HTML پروژه ساخته شده است. '
                'قالب: Markdown تک‌فایل (سازگار با استاندارد llms-full.txt). هر سند با مسیر نسبی، نوع و هش محتوا برچسب خورده. '
                'اسناد تکراری دقیق حذف شده‌اند (فهرستشان در انتها). فایل‌های باینری/تصویری/DXF در انتها فهرست شده‌اند.\n\n')
        f.write(f'- تعداد اسناد یکتا: **{len(all_docs)}**\n')
        f.write(f'- تعداد اسناد تکراری حذف‌شده: **{len(dups)}**\n')
        f.write(f'- مجموع نویسه‌های متن: **{total_chars:,}**\n')
        f.write(f'- مجموع تقریبی توکن (فارسی/انگلیسی مخلوط): **~{total_chars//3:,}**\n\n')
        f.write('## فهرست اسناد\n\n')
        for i, (rel, kind, txt, size) in enumerate(all_docs, 1):
            f.write(f'{i}. [`{rel}`](#doc-{i}) — {kind} — {len(txt):,} نویسه — هش `{sha(txt)}`\n')
        f.write('\n---\n\n')
        for i, (rel, kind, txt, size) in enumerate(all_docs, 1):
            f.write(f'<a id="doc-{i}"></a>\n\n')
            f.write(f'## سند {i}: `{rel}`\n\n')
            f.write(f'- نوع: {kind} | حجم فایل اصلی: {size:,} بایت | نویسه متن: {len(txt):,} | هش محتوا: `{sha(txt)}`\n\n')
            f.write(txt)
            f.write('\n\n---\n\n')
        f.write('## پیوست ۱: اسناد تکراری حذف‌شده (همان محتوا در سند دیگری موجود است)\n\n')
        for rel, first in dups:
            f.write(f'- `{rel}` ← تکراریِ `{first}`\n')
        f.write('\n## پیوست ۲: فایل‌های غیرمتنی (باینری/تصویر/DXF/ZIP خام)\n\n')
        for rel, note in binary_entries:
            f.write(f'- `{rel}` — {note}\n')

    # ---------- فایل فهرست جدا ----------
    with INDEX_OUT.open('w', encoding='utf-8') as f:
        f.write('# فهرست COZY_ALL_TEXT_FOR_AI.md\n\n')
        f.write(f'- اسناد یکتا: {len(all_docs)} | تکراری حذف‌شده: {len(dups)} | مجموع نویسه: {total_chars:,}\n\n')
        for i, (rel, kind, txt, size) in enumerate(all_docs, 1):
            f.write(f'{i}. `{rel}` — {kind} — {len(txt):,} نویسه\n')
        f.write('\n## تکراری‌های حذف‌شده\n\n')
        for rel, first in dups:
            f.write(f'- `{rel}` ← `{first}`\n')
        f.write('\n## فایل‌های غیرمتنی\n\n')
        for rel, note in binary_entries:
            f.write(f'- `{rel}` — {note}\n')

    print(f'docs unique: {len(all_docs)} (direct {len(docs)} + zip {len(zip_docs)})')
    print(f'duplicates removed: {len(dups)}')
    print(f'binary/other entries: {len(binary_entries)}')
    print(f'total chars: {total_chars:,}  approx tokens: ~{total_chars//3:,}')
    print(f'OUT: {OUT}  ({OUT.stat().st_size:,} bytes)')
    print(f'INDEX: {INDEX_OUT}  ({INDEX_OUT.stat().st_size:,} bytes)')
    for rel, first in dups[:25]:
        print(f'  DUP {rel} == {first}')

if __name__ == '__main__':
    main()
