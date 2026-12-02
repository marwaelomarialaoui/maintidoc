"""Vérifie l'environnement du livrable 2. Usage : python scripts/check_env.py"""
import importlib, os, shutil, sys, urllib.request, json
try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass
ok = True
def etat(nom, bon, detail=""):
    global ok; ok &= bool(bon); print(f"[{'OK' if bon else 'KO'}] {nom} {detail}")
v = sys.version_info
etat("Python 3.10 à 3.12", (3, 10) <= (v.major, v.minor) <= (3, 12), f"(version {v.major}.{v.minor}.{v.micro})")
for mod in ("pymupdf", "qdrant_client", "sentence_transformers", "torch", "open_clip", "PIL", "pytesseract", "easyocr",
            "fastapi", "uvicorn", "streamlit", "yaml", "pandas", "pytest"):
    try:
        m = importlib.import_module(mod); etat(f"module {mod}", True, getattr(m, "__version__", ""))
    except Exception as e:
        etat(f"module {mod}", False, f"-> {type(e).__name__}")
url = os.getenv("QDRANT_URL", "http://localhost:6333")
try:
    info = json.load(urllib.request.urlopen(url, timeout=3)); etat("Qdrant joignable", True, f"{url} (version serveur {info.get('version')})")
except Exception as e:
    etat("Qdrant joignable", False, f"{url} -> lancer : docker compose up -d")
t = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
etat("Tesseract installé", bool(t and (shutil.which(t) or os.path.exists(t))), t or "")
etat("corpus/inventaire.csv présent", os.path.exists("corpus/inventaire.csv"))
print("\nTout est prêt." if ok else "\nCorrigez les lignes [KO] avant de continuer.")
sys.exit(0 if ok else 1)
