import os
import logging
from datetime import datetime
from flask import render_template, request, redirect, url_for, flash, jsonify, session
from werkzeug.utils import secure_filename
from flask_login import login_user, logout_user, login_required, current_user
from app import app, db
from models import Email, Attachment, ServerSetting, DnsRecord, EmailStatus, User
from forms import LoginForm, RegistrationForm, ProfileEditForm, RequestResetForm, ResetPasswordForm
from email_manager import email_manager
from smtp_server import smtp_server, start_smtp_server, stop_smtp_server
from dns_utils import DnsChecker

# Add current datetime to all templates
@app.context_processor
def inject_now():
    return {'now': datetime.utcnow()}

# Configure logging
logger = logging.getLogger(__name__)

# Initialize the email manager with the app
logger.info("Initializing email manager with the Flask app")
email_manager.init_app(app)

# Start the SMTP server and email queue processor
def initialize_services():
    try:
        # Start the SMTP server
        start_smtp_server()
        
        # We don't need to explicitly start the queue processor here anymore
        # as it's now started within the email_manager.init_app method
        
        logger.info("Services initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize services: {e}")

# Call initialize_services when the app starts
with app.app_context():
    initialize_services()

# Home page
@app.route('/')
@login_required
def index():
    # Get email statistics
    total_emails = Email.query.count()
    queued = Email.query.filter_by(status=EmailStatus.QUEUED.value).count()
    sent = Email.query.filter_by(status=EmailStatus.SENT.value).count()
    failed = Email.query.filter_by(status=EmailStatus.FAILED.value).count()
    
    # Get server settings
    settings = ServerSetting.query.first()
    if not settings:
        settings = ServerSetting(
            smtp_host=app.config.get('SMTP_SERVER_HOST', '0.0.0.0'),
            smtp_port=app.config.get('SMTP_SERVER_PORT', 1025),
            domain_name=app.config.get('EMAIL_DOMAIN', 'localhost'),
            from_email=app.config.get('EMAIL_FROM', f"noreply@{app.config.get('EMAIL_DOMAIN', 'localhost')}")
        )
        db.session.add(settings)
        db.session.commit()
    
    # Get latest emails
    latest_emails = Email.query.order_by(Email.created_at.desc()).limit(10).all()
    
    return render_template(
        'index.html', 
        stats={
            'total': total_emails,
            'queued': queued,
            'sent': sent,
            'failed': failed
        },
        settings=settings,
        latest_emails=latest_emails
    )

# Compose email page
@app.route('/compose', methods=['GET', 'POST'])
@login_required
def compose():
    if request.method == 'POST':
        try:
            # Get form data
            sender = request.form['sender']
            recipients = request.form['recipients']
            cc = request.form.get('cc', '')
            bcc = request.form.get('bcc', '')
            subject = request.form['subject']
            body_plain = request.form['body_plain']
            body_html = request.form.get('body_html', '')
            
            # Process attachments
            attachments = []
            if 'attachments' in request.files:
                for file in request.files.getlist('attachments'):
                    if file.filename:
                        filename = secure_filename(file.filename)
                        content_type = file.content_type or 'application/octet-stream'
                        data = file.read()
                        
                        attachments.append({
                            'filename': filename,
                            'content_type': content_type,
                            'data': data
                        })
            
            # Queue the email
            email_id = email_manager.queue_email(
                sender=sender,
                recipients=recipients,
                cc=cc,
                bcc=bcc,
                subject=subject,
                body_plain=body_plain,
                body_html=body_html,
                attachments=attachments
            )
            
            flash(f'Email queued successfully! ID: {email_id}', 'success')
            return redirect(url_for('sent'))
        
        except Exception as e:
            logger.error(f"Failed to queue email: {e}")
            flash(f'Failed to queue email: {str(e)}', 'danger')
    
    # Get default sender from settings
    settings = ServerSetting.query.first()
    default_sender = settings.from_email if settings else app.config.get('EMAIL_FROM', '')
    
    return render_template('compose.html', default_sender=default_sender)

# Sent emails page
@app.route('/sent')
@login_required
def sent():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    emails = Email.query.order_by(Email.created_at.desc()).paginate(page=page, per_page=per_page)
    
    return render_template('sent.html', emails=emails)

# Email details
@app.route('/email/<int:email_id>')
@login_required
def email_detail(email_id):
    email = Email.query.get_or_404(email_id)
    attachments = Attachment.query.filter_by(email_id=email_id).all()
    
    return render_template('email_detail.html', email=email, attachments=attachments)

# Server settings page
@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    settings = ServerSetting.query.first()
    if not settings:
        settings = ServerSetting(
            smtp_host=app.config.get('SMTP_SERVER_HOST', '0.0.0.0'),
            smtp_port=app.config.get('SMTP_SERVER_PORT', 1025),
            domain_name=app.config.get('EMAIL_DOMAIN', 'localhost'),
            from_email=app.config.get('EMAIL_FROM', f"noreply@{app.config.get('EMAIL_DOMAIN', 'localhost')}")
        )
        db.session.add(settings)
        db.session.commit()
    
    if request.method == 'POST':
        try:
            # Update settings
            settings.smtp_host = request.form['smtp_host']
            settings.smtp_port = int(request.form['smtp_port'])
            settings.domain_name = request.form['domain_name']
            settings.from_email = request.form['from_email']
            settings.require_auth = 'require_auth' in request.form
            settings.username = request.form.get('username', '')
            settings.password = request.form.get('password', '')
            settings.use_tls = 'use_tls' in request.form
            
            db.session.commit()
            
            # Update app config
            app.config['SMTP_SERVER_HOST'] = settings.smtp_host
            app.config['SMTP_SERVER_PORT'] = settings.smtp_port
            app.config['EMAIL_DOMAIN'] = settings.domain_name
            app.config['EMAIL_FROM'] = settings.from_email
            app.config['EMAIL_USERNAME'] = settings.username
            app.config['EMAIL_PASSWORD'] = settings.password
            app.config['EMAIL_USE_TLS'] = settings.use_tls
            
            # Restart the SMTP server with new settings
            stop_smtp_server()
            start_smtp_server()
            
            flash('Settings updated successfully!', 'success')
            return redirect(url_for('settings'))
        
        except Exception as e:
            logger.error(f"Failed to update settings: {e}")
            flash(f'Failed to update settings: {str(e)}', 'danger')
    
    return render_template('settings.html', settings=settings)

# Email queue page
@app.route('/queue')
@login_required
def queue():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    queued_emails = Email.query.filter_by(status=EmailStatus.QUEUED.value).order_by(Email.created_at).paginate(page=page, per_page=per_page)
    
    return render_template('queue.html', emails=queued_emails)

# DNS check page
@app.route('/dns_check', methods=['GET', 'POST'])
@login_required
def dns_check():
    dns_checker = DnsChecker()
    
    if request.method == 'POST':
        domain = request.form['domain']
        
        # Check DNS records
        results = dns_checker.check_all_records(domain)
        
        # Generate sample records
        sample_records = dns_checker.generate_dns_records(domain)
        
        return render_template('dns_check.html', domain=domain, results=results, sample_records=sample_records)
    
    # Get the domain from settings
    settings = ServerSetting.query.first()
    domain = settings.domain_name if settings else app.config.get('EMAIL_DOMAIN', 'localhost')
    
    # Get existing DNS records from the database
    records = DnsRecord.query.all()
    
    return render_template('dns_check.html', domain=domain, records=records)

# API endpoint to check email status
@app.route('/api/email_status/<int:email_id>', methods=['GET'])
@login_required
def api_email_status(email_id):
    status = email_manager.get_email_status(email_id)
    
    if not status:
        return jsonify({'error': 'Email not found'}), 404
    
    return jsonify(status)

# API endpoint to retry a failed email
@app.route('/api/retry_email/<int:email_id>', methods=['POST'])
@login_required
def api_retry_email(email_id):
    try:
        email = Email.query.get_or_404(email_id)
        
        if email.status != EmailStatus.FAILED.value:
            return jsonify({'error': 'Email is not in failed status'}), 400
        
        # Update email status to queued
        email.status = EmailStatus.QUEUED.value
        email.error_message = None
        db.session.commit()
        
        return jsonify({'message': 'Email queued for retry'})
    
    except Exception as e:
        logger.error(f"Failed to retry email: {e}")
        return jsonify({'error': str(e)}), 500

# API endpoint to cancel a queued email
@app.route('/api/cancel_email/<int:email_id>', methods=['POST'])
@login_required
def api_cancel_email(email_id):
    try:
        email = Email.query.get_or_404(email_id)
        
        if email.status != EmailStatus.QUEUED.value:
            return jsonify({'error': 'Email is not in queued status'}), 400
        
        # Update email status to cancelled
        email.status = 'cancelled'
        db.session.commit()
        
        return jsonify({'message': 'Email cancelled'})
    
    except Exception as e:
        logger.error(f"Failed to cancel email: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/delete_email/<int:email_id>', methods=['DELETE'])
@login_required
def api_delete_email(email_id):
    try:
        email = Email.query.get_or_404(email_id)
        
        # Delete associated attachments first
        Attachment.query.filter_by(email_id=email.id).delete()
        
        # Delete the email
        db.session.delete(email)
        db.session.commit()
        
        return jsonify({'message': 'Email deleted'})
    
    except Exception as e:
        logger.error(f"Failed to delete email: {e}")
        return jsonify({'error': str(e)}), 500

# User registration route
@app.route('/register', methods=['GET', 'POST'])
def register():
    # Redirect if user is already logged in
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(
            username=form.username.data,
            email=form.email.data
        )
        user.set_password(form.password.data)
        
        try:
            db.session.add(user)
            db.session.commit()
            flash('Registration successful! You can now log in.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            logger.error(f"Registration error: {e}")
            flash(f'Registration failed: {str(e)}', 'danger')
    
    return render_template('register.html', form=form)

# User login route
@app.route('/login', methods=['GET', 'POST'])
def login():
    # Redirect if user is already logged in
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        
        if user and user.check_password(form.password.data):
            # Update last login time
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            # Log the user in
            login_user(user, remember=form.remember_me.data)
            
            # Get the next page from the request, or default to index
            next_page = request.args.get('next')
            if not next_page or not next_page.startswith('/'):
                next_page = url_for('index')
                
            flash(f'Welcome back, {user.username}!', 'success')
            return redirect(next_page)
        else:
            flash('Login failed. Please check your username and password.', 'danger')
    
    return render_template('login.html', form=form)

# User logout route
@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    form = ProfileEditForm()
    if request.method == 'GET':
        form.username.data = current_user.username
        form.email.data = current_user.email
    
    if form.validate_on_submit():
        try:
            current_user.username = form.username.data
            current_user.email = form.email.data
            if form.new_password.data:
                current_user.set_password(form.new_password.data)
            
            db.session.add(current_user)
            db.session.commit()
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('index'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating profile: {str(e)}', 'danger')
            logger.error(f"Profile update error: {e}")
    
    return render_template('profile_edit.html', form=form)
@app.route('/reset_password_request', methods=['GET', 'POST'])
def reset_password_request():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = RequestResetForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user:
            # Send password reset email
            flash('Check your email for instructions to reset your password', 'info')
            return redirect(url_for('login'))
        flash('Email address not found', 'error')
    return render_template('reset_password_request.html', form=form)

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    user = User.verify_reset_token(token)
    if not user:
        flash('Invalid or expired reset token', 'error')
        return redirect(url_for('reset_password_request'))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash('Your password has been reset!', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html', form=form)
