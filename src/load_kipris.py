"""KIPRIS 웹 엑셀 내보내기를 읽어 하나의 CSV로 합친다.
KIPRIS 엑셀은 styles.xml이 깨져 있어 openpyxl이 못 읽으므로 스타일만 비우고 읽는다."""
import io, sys, zipfile
import pandas as pd

EMPTY_STYLE = b'<?xml version="1.0"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'

def read_kipris(path):
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as zi, zipfile.ZipFile(buf, "w") as zo:
        for n in zi.namelist():
            if n.endswith("/"):
                continue
            zo.writestr(n, EMPTY_STYLE if n == "xl/styles.xml" else zi.read(n))
    return pd.read_excel(io.BytesIO(buf.getvalue()), header=7)

if __name__ == "__main__":
    *srcs, out = sys.argv[1:]
    d = pd.concat([read_kipris(p) for p in srcs], ignore_index=True)
    d.to_csv(out, index=False, encoding="utf-8-sig")
    print(len(d), d["출원번호"].nunique())
