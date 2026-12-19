# -*- coding: utf-8 -*-
"""صحت‌سنجی COZY_ALL_TEXT_FOR_AI.md: خوانایی، شمارش، لنگرها، نمونه‌برداری و تطبیق با اصل."""
import re, sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
t = Path('COZY_ALL_TEXT_FOR_AI.md').read_text(encoding='utf-8')
print('total chars:', len(t))
anchors = re.findall(r'<a id="doc-(\d+)"></a>', t)
print('anchors:', len(anchors), 'min/max:', min(map(int, anchors)), max(map(int, anchors)))
print('anchors sequential 1..N:', [int(a) for a in anchors] == list(range(1, len(anchors) + 1)))
seg_count = len(re.findall(r'<a id="doc-\d+"></a>', t))
print('segment anchors (incl. appended):', seg_count)
heads = re.findall(r'^## سند (\d+):', t, flags=re.M)
print('doc headings:', len(heads), '| match anchors:', len(heads) == len(anchors))
toc = re.findall(r'^\d+\. \[', t, flags=re.M)
print('toc entries:', len(toc))
print('replacement char U+FFFD:', t.count('\ufffd'))
print('appendix1:', 'پیوست ۱' in t, '| appendix2:', 'پیوست ۲' in t)
parts = t.split('<a id="doc-')
empties = []
for p in parts[1:]:
    header = p.split('---')[0] if '---' in p else p[:150]
    body = p[len(p.split(chr(10), 12)[-1]) :] if False else p
    if len(p) < 300:
        empties.append(p[:120].replace('\n', ' '))
print('suspiciously short docs (<300 chars incl header):', len(empties))
for e in empties[:12]:
    print('  SHORT:', e)

# نمونه‌برداری: هر منبع کلیدی باید در فایل باشد و چند کلمه شاخص داشته باشد
samples = {
    'manuals_archive/official/N83MZ_POH_R7_owners_manual.pdf': ['Owner', 'N83MZ', 'Revision'],
    'manuals_archive/newsletters_extracted/news_44.pdf': [],
    'flight_test_db/flight_test_db.json': ['crosswind_takeoff_limit', '15'],
    'cozy_design_spec.json': [],
    'DISCREPANCY_REPORT_FA.md': [],
    'COMPLETE_PLAN_FA.md': [],
}
print('\n--- نمونه‌برداری منابع در فایل واحد ---')
for rel, keys in samples.items():
    i = t.find(f'## سند ')
    pos = t.find(f'`{rel}`')
    # عنوان سند را پیدا کن
    m = re.search(r'## سند \d+: `' + re.escape(rel) + r'`', t)
    if not m:
        print(f'  MISSING: {rel}')
        continue
    seg = t[m.start(): m.start() + 4000]
    printable = sum(1 for c in seg if c.isprintable() or c in '\n\t')
    print(f'  OK {rel} | segment printable% {printable/max(len(seg),1)*100:.1f} | keys:', {k: (k in seg or k in t[max(0,m.start()-200):m.start()+20000]) for k in keys})
