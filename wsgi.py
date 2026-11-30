import os
from waitress import serve
from app import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    print(f"Serving Sunny Jewelry & Accessories (Production WSGI) on http://127.0.0.1:{port}")
    serve(app, host="0.0.0.0", port=port, threads=6)
