"""Root launcher for DocMind AI."""

import os
import sys
import uvicorn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
API_DIR = os.path.join(BASE_DIR, "api")
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)

if __name__ == "__main__":
    print("=" * 60)
    print("  🚀 Starting DocMind AI — API Documentation Agent")
    print("  🌐 Dashboard: http://localhost:8000")
    print("  📚 API Docs:  http://localhost:8000/docs")
    print("=" * 60)
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        app_dir=BASE_DIR,
        reload_excludes=["api/data/*", "data/*", "*.sqlite3", "*.bin"],
    )
