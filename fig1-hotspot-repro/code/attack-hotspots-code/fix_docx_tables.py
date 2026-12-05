import sys
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

src, dst = sys.argv[1], sys.argv[2]
doc = Document(src)
TEXT = 9360
WIDTHS = {
    2: [0.30, 0.70],
    3: [0.30, 0.35, 0.35],
    4: [0.18, 0.32, 0.22, 0.28],
    5: [0.24, 0.19, 0.19, 0.19, 0.19],
    6: [0.22, 0.156, 0.156, 0.156, 0.156, 0.156],
    7: [0.15, 0.12, 0.12, 0.12, 0.10, 0.22, 0.17],
}
for t in doc.tables:
    n = max(len(r.cells) for r in t.rows)
    if n == 0:
        continue
    tbl = t._tbl
    tblPr = tbl.tblPr
    for el in tblPr.findall(qn('w:tblW')):
        tblPr.remove(el)
    tw = OxmlElement('w:tblW')
    tw.set(qn('w:w'), '5000'); tw.set(qn('w:type'), 'pct')
    tblPr.append(tw)
    for el in tblPr.findall(qn('w:tblLayout')):
        tblPr.remove(el)
    lay = OxmlElement('w:tblLayout'); lay.set(qn('w:type'), 'fixed')
    tblPr.append(lay)
    grid = tbl.find(qn('w:tblGrid'))
    if grid is None:
        grid = OxmlElement('w:tblGrid')
        tblPr.addnext(grid)
    for ch in list(grid):
        grid.remove(ch)
    fracs = WIDTHS.get(n, [1.0 / n] * n)
    if len(fracs) != n:
        fracs = [1.0 / n] * n
    widths = [int(TEXT * f) for f in fracs]
    for w in widths:
        gc = OxmlElement('w:gridCol'); gc.set(qn('w:w'), str(w))
        grid.append(gc)
    for row in t.rows:
        for cell, w in zip(row.cells, widths):
            tcPr = cell._tc.get_or_add_tcPr()
            for el in tcPr.findall(qn('w:tcW')):
                tcPr.remove(el)
            cw = OxmlElement('w:tcW'); cw.set(qn('w:w'), str(w)); cw.set(qn('w:type'), 'dxa')
            tcPr.append(cw)
doc.save(dst)
print('saved', dst)
