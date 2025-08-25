from datetime import datetime
from app import db
from enum import Enum
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

class EmailStatus(Enum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    DELIVERED = "delivered"
    
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)
    
    def set_password(self, password):
        """Set password hash."""
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        """Check password against stored hash."""
        return check_password_hash(self.password_hash, password)
    
    def get_reset_token(self, expires_in=1800):
        """Generate password reset token."""
        serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        return serializer.dumps(self.id, salt='password-reset-salt')

    @staticmethod
    def verify_reset_token(token, expires_in=1800):
        """Verify password reset token."""
        serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        try:
            user_id = serializer.loads(token, salt='password-reset-salt', max_age=expires_in)
            return User.query.get(user_id)
        except:
            return None

    def __repr__(self):
        return f'<User {self.username}>'
    
class Email(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender = db.Column(db.String(120), nullable=False)
    recipients = db.Column(db.Text, nullable=False)  # Comma-separated list of recipients
    cc = db.Column(db.Text, nullable=True)  # Comma-separated list of CC recipients
    bcc = db.Column(db.Text, nullable=True)  # Comma-separated list of BCC recipients
    subject = db.Column(db.String(256), nullable=False)
    body_plain = db.Column(db.Text, nullable=False)
    body_html = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default=EmailStatus.QUEUED.value)
    sent_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    
    def __repr__(self):
        return f'<Email {self.id}: {self.subject}>'
    
class Attachment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email_id = db.Column(db.Integer, db.ForeignKey('email.id'), nullable=False)
    filename = db.Column(db.String(256), nullable=False)
    content_type = db.Column(db.String(128), nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)
    
    def __repr__(self):
        return f'<Attachment {self.id}: {self.filename}>'
    
class ServerSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    smtp_host = db.Column(db.String(128), nullable=False, default="0.0.0.0")
    smtp_port = db.Column(db.Integer, nullable=False, default=1025)
    domain_name = db.Column(db.String(256), nullable=False, default="localhost")
    from_email = db.Column(db.String(256), nullable=False, default="noreply@localhost")
    require_auth = db.Column(db.Boolean, default=False)
    username = db.Column(db.String(128), nullable=True)
    password = db.Column(db.String(256), nullable=True)
    use_tls = db.Column(db.Boolean, default=False)
    
    def __repr__(self):
        return f'<ServerSetting {self.id}: {self.domain_name}>'
    
class DnsRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    record_type = db.Column(db.String(20), nullable=False)  # MX, SPF, DKIM, DMARC
    record_name = db.Column(db.String(256), nullable=False)
    record_value = db.Column(db.Text, nullable=False)
    is_valid = db.Column(db.Boolean, default=False)
    last_checked = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<DnsRecord {self.id}: {self.record_type}>'
