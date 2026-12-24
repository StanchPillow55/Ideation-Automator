import os; from typing import Tuple
def _read_local(p): 
    try: return open(p,"r",encoding="utf-8",errors="ignore").read()
    except Exception: return "Stub content (binary/unreadable)."
def fetch_pdf_stub(path)->str: return f"Stub extracted text from PDF file: {os.path.basename(path)}."
def fetch_text(path)->str: return _read_local(path)
def ingest_by_type(source_type,url_or_path)->Tuple[str,str]:
    st=source_type.lower()
    if st=="pdf": return fetch_pdf_stub(url_or_path or ""),"en"
    if st in {"text","markdown"}: return fetch_text(url_or_path or ""),"en"
    return "Unsupported source type.","en"
