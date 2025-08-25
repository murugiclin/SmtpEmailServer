import asyncio
import logging
import os
import smtplib
import threading
import aiosmtpd.controller
from aiosmtpd.handlers import Message
from aiosmtpd.smtp import SMTP as SMTPServer
from email.message import EmailMessage
from app import app, db
from models import Email, EmailStatus

logger = logging.getLogger(__name__)

class CustomSMTPHandler(Message):
    """Custom SMTP handler for incoming mail."""
    
    async def handle_DATA(self, server, session, envelope):
        """Handle incoming email data."""
        try:
            # Process the received email
            peer = session.peer
            mailfrom = envelope.mail_from
            rcpttos = envelope.rcpt_tos
            data = envelope.content
            
            logger.info(f'Received mail from {mailfrom} to {rcpttos}')
            
            # Store the message in the database
            # This is mostly for demo purposes as we're focusing on outgoing mail
            message = EmailMessage()
            message.set_content(data.decode('utf8', errors='replace'))
            
            with app.app_context():
                email = Email(
                    sender=mailfrom,
                    recipients=','.join(rcpttos),
                    subject=message.get('Subject', 'No Subject'),
                    body_plain=message.get_content(),
                    status=EmailStatus.DELIVERED.value
                )
                db.session.add(email)
                db.session.commit()
            
            return '250 Message accepted for delivery'
        
        except Exception as e:
            logger.error(f'Error handling mail: {e}')
            return '500 Error processing mail'
    
    async def handle_message(self, message):
        """Required implementation of handle_message abstract method."""
        # This is not used as we're using handle_DATA instead,
        # but the method must be implemented as it's abstract
        return

class SMTPServerController:
    """Controller for the SMTP server."""
    
    def __init__(self):
        self.controller = None
        self.server_thread = None
        self.is_running = False
    
    def start(self, host='0.0.0.0', port=1025):
        """Start the SMTP server."""
        if self.is_running:
            logger.warning("SMTP server is already running")
            return
        
        try:
            # Create the SMTP server
            handler = CustomSMTPHandler()
            self.controller = aiosmtpd.controller.Controller(
                handler, 
                hostname=host,
                port=port
            )
            
            # Start the controller in a separate thread
            self.server_thread = threading.Thread(
                target=self.controller.start,
                daemon=True
            )
            self.server_thread.start()
            
            self.is_running = True
            logger.info(f"SMTP server started on {host}:{port}")
            
        except Exception as e:
            logger.error(f"Failed to start SMTP server: {e}")
            raise
    
    def stop(self):
        """Stop the SMTP server."""
        if not self.is_running:
            logger.warning("SMTP server is not running")
            return
        
        try:
            self.controller.stop()
            self.is_running = False
            logger.info("SMTP server stopped")
        except Exception as e:
            logger.error(f"Failed to stop SMTP server: {e}")
            raise

# Singleton instance of the SMTP server controller
smtp_server = SMTPServerController()

def start_smtp_server():
    """Start the SMTP server with the configured settings."""
    host = app.config.get('SMTP_SERVER_HOST', '0.0.0.0')
    # Use a different port (2525) to avoid conflicts with web traffic
    port = app.config.get('SMTP_SERVER_PORT', 2525)
    
    # Start the SMTP server
    smtp_server.start(host, port)
    logger.info(f"SMTP server started on {host}:{port}")

def stop_smtp_server():
    """Stop the SMTP server."""
    smtp_server.stop()
    logger.info("SMTP server stopped")
