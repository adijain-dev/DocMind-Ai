import os
from dotenv import load_dotenv

# Base directory for the API package
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load environment variables from api/.env first, falling back to CWD .env
env_file_path = os.path.join(BASE_DIR, ".env")
if os.path.exists(env_file_path):
    load_dotenv(dotenv_path=env_file_path)
else:
    load_dotenv()

# Groq LLM configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Absolute paths so running from any working directory behaves consistently
UPLOAD_FOLDER = os.path.join(BASE_DIR, "data", "uploads")
CHROMA_DB_PATH = os.path.join(BASE_DIR, "data", "chroma_db")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

# Document chunking defaults
MAX_CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
