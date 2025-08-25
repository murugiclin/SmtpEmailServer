import os
import logging
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from sqlalchemy.orm import DeclarativeBase

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

class Base(DeclarativeBase):
    pass

# Initialize database
db = SQLAlchemy(model_class=Base)

# Create Flask app
app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET")  # Must be set in Secrets

# Configure PostgreSQL database
database_url = os.environ.get("DATABASE_URL", "sqlite:///smtp_server.db")
# Fix potential issue with the prefix for some cloud providers
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_recycle": 300,
    "pool_pre_ping": True,
}
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Configure email server settings
app.config["SMTP_SERVER_HOST"] = os.environ.get("SMTP_SERVER_HOST", "0.0.0.0")
app.config["SMTP_SERVER_PORT"] = int(os.environ.get("SMTP_SERVER_PORT", 2525))  # Use port 2525 for SMTP
app.config["EMAIL_DOMAIN"] = os.environ.get("EMAIL_DOMAIN", "localhost")
app.config["EMAIL_FROM"] = os.environ.get("EMAIL_FROM", f"noreply@{app.config['EMAIL_DOMAIN']}")
app.config["EMAIL_USERNAME"] = os.environ.get("EMAIL_USERNAME", "")
app.config["EMAIL_PASSWORD"] = os.environ.get("EMAIL_PASSWORD", "")

# Initialize database with app
db.init_app(app)

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'  # Specify the login route
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    from models import User
    return User.query.get(int(user_id))

# Create all tables
with app.app_context():
    # Import models here so their tables are created
    import models  # noqa: F401
    db.create_all()
    logger.info("Database tables created")
