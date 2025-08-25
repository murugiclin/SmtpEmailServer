import os
import logging
import smtplib
import threading
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from flask import current_app
from app import db
from models import Email, Attachment, EmailStatus

logger = logging.getLogger(__name__)

class EmailManager:
    """Manages email sending and queueing operations."""
    
    def __init__(self, app=None):
        self.app = app
        self.queue_thread = None
        self.should_continue = False
        self.is_running = False
        self._initialized = False
        
        if app is not None:
            self.init_app(app)
    
    def init_app(self, app):
        """Initialize with the Flask app."""
        self.app = app
        
        # Register a function to be called when the application shuts down
        app.teardown_appcontext(self.teardown)
        
        # Mark as initialized to prevent duplicate initialization
        self._initialized = True
        
        # Start processing queued emails on init 
        # In a separate thread to avoid blocking app startup
        def delayed_start():
            import time
            time.sleep(3)  # Give the app a moment to fully initialize
            with app.app_context():
                self.start_queue_processing()
                
                # Also start the health check monitor
                self.start_health_monitor()
        
        if not self.queue_thread or not self.queue_thread.is_alive():
            threading.Thread(target=delayed_start, daemon=True).start()
            
        logger.info(f"Email manager initialized with Flask app: {app.import_name}")
        
    def start_health_monitor(self):
        """Start a health monitoring thread to restart the queue processor if it dies."""
        def health_monitor_worker():
            while True:
                try:
                    time.sleep(30)  # Check every 30 seconds
                    
                    # If there's a thread but it's not marked as running, restart it
                    if (self.queue_thread is None or not self.queue_thread.is_alive() or 
                            not self.is_running):
                        logger.warning("Health monitor detected queue processor is not running, restarting")
                        with self.app.app_context():
                            self.start_queue_processing()
                except Exception as e:
                    logger.error(f"Error in health monitor: {e}")
                    time.sleep(10)  # Sleep a bit longer after an error
        
        # Start the health monitor in its own thread
        threading.Thread(target=health_monitor_worker, daemon=True).start()
        logger.info("Email queue health monitor started")
    
    def teardown(self, exception):
        """Clean up resources on app shutdown."""
        self.stop_queue_processing()
    
    def start_queue_processing(self):
        """Start background thread to process the email queue."""
        # Check if we already have a running thread
        if self.queue_thread is not None and self.queue_thread.is_alive():
            # Only return if we know the thread is actually running
            if self.is_running:
                logger.info("Email queue processor is already running")
                return
            else:
                # Thread exists but is not marked as running - something might be wrong
                logger.warning("Email queue processor thread exists but is not marked as running, restarting")
        
        # Ensure we have a valid app context
        if self.app is None:
            logger.error("Cannot start queue processor without an app context")
            return
            
        # Reset any existing thread that might be in a bad state
        self.stop_queue_processing()
        
        # Start a new thread
        self.should_continue = True
        self.is_running = False  # Will be set to True in the worker thread when it starts
        self.queue_thread = threading.Thread(
            target=self._process_queue_worker,
            daemon=True
        )
        self.queue_thread.start()
        logger.info("Email queue processor started")
    
    def stop_queue_processing(self):
        """Stop the email queue processor."""
        if self.queue_thread is None or not self.queue_thread.is_alive():
            logger.warning("Email queue processor is not running")
            return
        
        self.should_continue = False
        # Avoid joining the current thread (which can cause errors)
        if threading.current_thread() != self.queue_thread:
            try:
                self.queue_thread.join(timeout=5.0)  # Wait for the thread to finish
            except Exception as e:
                logger.error(f"Error stopping queue thread: {e}")
        
        # Reset the thread
        self.queue_thread = None
        logger.info("Email queue processor stopped")
    
    def _process_queue_worker(self):
        """Background worker to process the email queue."""
        logger.info("Email queue processor worker started")
        
        try:
            # Mark the service as running
            self.is_running = True
            
            while self.should_continue:
                try:
                    # Skip processing if app is not set
                    if self.app is None:
                        logger.warning("Email queue processor has no app context")
                        time.sleep(5)
                        continue
                    
                    # Mark that we're active
                    if not self.is_running:
                        self.is_running = True
                        logger.info("Email queue processor resumed activity")
                        
                    with self.app.app_context():
                        # Get the next queued email
                        email = Email.query.filter_by(status=EmailStatus.QUEUED.value).order_by(Email.created_at).first()
                        
                        if email:
                            logger.info(f"Processing email id={email.id} with subject='{email.subject}'")
                            
                            try:
                                self._send_email(email)
                                
                                # Update the email status
                                email.status = EmailStatus.SENT.value
                                email.sent_at = datetime.utcnow()
                                db.session.commit()
                                logger.info(f"Sent email id={email.id}")
                                
                            except Exception as e:
                                logger.error(f"Failed to send email id={email.id}: {e}")
                                
                                # Update the email status
                                email.status = EmailStatus.FAILED.value
                                email.error_message = str(e)
                                db.session.commit()
                        
                        # Sleep a bit before checking for more emails
                        time.sleep(5)
                
                except Exception as e:
                    logger.error(f"Error in email queue processor: {e}")
                    try:
                        # Ensure the session is rolled back on error
                        db.session.rollback()
                    except:
                        pass
                    time.sleep(10)  # Sleep for a shorter time before retrying
                    
        except Exception as e:
            logger.error(f"Fatal error in email queue processor: {e}")
        finally:
            # Mark the service as stopped
            self.is_running = False
            logger.warning("Email queue processor stopped unexpectedly")
    
    def _send_email(self, email):
        """Send an email using SMTP."""
        # Create a multipart message
        msg = MIMEMultipart('alternative')
        msg['From'] = email.sender
        msg['Subject'] = email.subject
        
        # Add a Message-ID header for better deliverability
        import uuid
        from email.utils import formatdate, make_msgid
        msg['Message-ID'] = make_msgid(domain=self.app.config.get('EMAIL_DOMAIN', 'example.com'))
        msg['Date'] = formatdate(localtime=True)
        
        # Add recipients
        recipients = email.recipients.split(',')
        msg['To'] = ', '.join(recipients)
        
        # Add CC recipients
        cc_recipients = []
        if email.cc:
            cc_recipients = email.cc.split(',')
            msg['Cc'] = ', '.join(cc_recipients)
        
        # Add BCC recipients (not in headers, but in the recipients list)
        bcc_recipients = []
        if email.bcc:
            bcc_recipients = email.bcc.split(',')
        
        # Combine all recipients
        all_recipients = recipients + cc_recipients + bcc_recipients
        
        # Add plain text body
        msg.attach(MIMEText(email.body_plain, 'plain'))
        
        # Add HTML body if available
        if email.body_html:
            msg.attach(MIMEText(email.body_html, 'html'))
        
        # Add attachments
        attachments = Attachment.query.filter_by(email_id=email.id).all()
        for attachment in attachments:
            part = MIMEApplication(attachment.data)
            part.add_header('Content-Disposition', 'attachment', filename=attachment.filename)
            part.add_header('Content-Type', attachment.content_type)
            msg.attach(part)
        
        # Get SMTP settings from app config
        smtp_host = self.app.config.get('SMTP_SERVER_HOST', 'localhost')
        smtp_port = self.app.config.get('SMTP_SERVER_PORT', 2525)  # Use the correct port number
        use_tls = self.app.config.get('EMAIL_USE_TLS', False)
        username = self.app.config.get('EMAIL_USERNAME')
        password = self.app.config.get('EMAIL_PASSWORD')
        
        # SPF header for better deliverability
        domain = self.app.config.get('EMAIL_DOMAIN', 'example.com')
        
        try:
            # Connect to SMTP server and send email
            if use_tls:
                server = smtplib.SMTP(smtp_host, smtp_port)
                server.starttls()
            else:
                server = smtplib.SMTP(smtp_host, smtp_port)
            
            if username and password:
                server.login(username, password)
            
            server.send_message(msg, from_addr=email.sender, to_addrs=all_recipients)
            server.quit()
            logger.info(f"Email sent successfully to {email.recipients}")
            
        except smtplib.SMTPServerDisconnected:
            logger.error("SMTP server disconnected unexpectedly")
            raise Exception("SMTP server disconnected unexpectedly")
        except smtplib.SMTPResponseException as e:
            error_code = str(e.smtp_code)
            error_message = str(e.smtp_error)
            logger.error(f"SMTP error {error_code}: {error_message}")
            raise Exception(f"SMTP error {error_code}: {error_message}")
        except Exception as e:
            logger.error(f"Unexpected error sending email: {str(e)}")
            raise
    
    def queue_email(self, sender, recipients, subject, body_plain, body_html=None, cc=None, bcc=None, attachments=None):
        """Queue an email for sending."""
        try:
            # Create the email record
            email = Email(
                sender=sender,
                recipients=recipients,
                cc=cc,
                bcc=bcc,
                subject=subject,
                body_plain=body_plain,
                body_html=body_html,
                status=EmailStatus.QUEUED.value
            )
            db.session.add(email)
            db.session.flush()  # Get the email ID
            
            # Add attachments if any
            if attachments:
                for attachment in attachments:
                    att = Attachment(
                        email_id=email.id,
                        filename=attachment['filename'],
                        content_type=attachment['content_type'],
                        data=attachment['data']
                    )
                    db.session.add(att)
            
            db.session.commit()
            logger.info(f"Queued email id={email.id} with subject='{subject}'")
            
            return email.id
        
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to queue email: {e}")
            raise
    
    def get_email_status(self, email_id):
        """Get the status of an email."""
        try:
            email = Email.query.get(email_id)
            if not email:
                return None
            
            return {
                'id': email.id,
                'status': email.status,
                'sent_at': email.sent_at,
                'error_message': email.error_message
            }
        
        except Exception as e:
            logger.error(f"Failed to get email status: {e}")
            return None

# Initialize email manager
email_manager = EmailManager()
