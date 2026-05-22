import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-prod")

    # MySQL
    MYSQL_HOST     = os.getenv("MYSQL_HOST",     "localhost")
    MYSQL_USER     = os.getenv("MYSQL_USER",     "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DB       = os.getenv("MYSQL_DB",       "face_attendance")
    MYSQL_PORT     = int(os.getenv("MYSQL_PORT", 3306))

    # Face recognition settings
    FACE_DATA_DIR       = os.path.join(os.path.dirname(__file__), "face_data")
    MODEL_PATH          = os.path.join(os.path.dirname(__file__), "models", "face_model.yml")
    CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "70"))  # max distance (lower = more similar)
    TRAIN_SAMPLE_COUNT  = int(os.getenv("TRAIN_SAMPLE_COUNT", "30"))        # samples per student