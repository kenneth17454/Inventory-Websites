from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
from mysql.connector import Error
import bcrypt
from functools import wraps
import base64
import os
import uuid
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

app = Flask(__name__)
app.secret_key = 'actutek_inventory_secret_key_2024'

# Global context processor to make overdue_count available in all templates
@app.context_processor
def inject_overdue_count():
    overdue_count = 0
    overdue_requests = []
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Count overdue items
            cursor.execute("""
                SELECT COUNT(*) as overdue_count
                FROM requests 
                WHERE expected_return_date < CURDATE() AND status != 'Returned' AND request_type != 'return'
            """)
            result = cursor.fetchone()
            overdue_count = result['overdue_count'] if result else 0
            
            # Get overdue requests details
            if overdue_count > 0:
                cursor.execute("""
                    SELECT user_id, item_name, expected_return_date
                    FROM requests 
                    WHERE expected_return_date < CURDATE() AND status != 'Returned' AND request_type != 'return'
                    ORDER BY expected_return_date ASC
                    LIMIT 5
                """)
                overdue_requests = cursor.fetchall()
            
            cursor.close()
        except Exception as e:
            print(f"Error getting overdue count: {e}")
            overdue_count = 0
            overdue_requests = []
        finally:
            connection.close()
    
    return dict(overdue_count=overdue_count, overdue_requests=overdue_requests)

# MySQL Configuration using mysql.connector
def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host='127.0.0.1',
            user='root',
            password='dxadmin@456',
            database='inventory'
        )
        return connection
    except Error as e:
        print(f"Database connection error: {e}")
        return None

# Database migration to add signature column
def migrate_signature_column():
    """Add signature column to requests table if it doesn't exist"""
    connection = get_db_connection()
    if not connection:
        return
    
    try:
        cursor = connection.cursor()
        # Check if signature column exists
        cursor.execute("""
            SELECT COLUMN_NAME 
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = 'inventory' 
            AND TABLE_NAME = 'requests' 
            AND COLUMN_NAME = 'signature'
        """)
        result = cursor.fetchone()
        
        if not result:
            # Add signature column
            cursor.execute("""
                ALTER TABLE requests 
                ADD COLUMN signature LONGTEXT
            """)
            connection.commit()
            print("Signature column added to requests table")
        else:
            print("Signature column already exists")
            
        cursor.close()
    except Exception as e:
        print(f"Migration error: {e}")
    finally:
        connection.close()

# Helper function to save base64 signature as PNG file
def save_signature_file(base64_data):
    """Save base64 signature data as PNG file and return the file path"""
    if not base64_data:
        return None
    
    try:
        # Remove data URL prefix if present (e.g., "data:image/png;base64,")
        if ',' in base64_data:
            base64_data = base64_data.split(',')[1]
        
        # Generate unique filename
        filename = f"signature_{uuid.uuid4().hex}.png"
        filepath = os.path.join('static', 'signatures', filename)
        
        # Decode base64 and save as file
        image_data = base64.b64decode(base64_data)
        with open(filepath, 'wb') as f:
            f.write(image_data)
        
        # Return relative path for database storage
        return f"signatures/{filename}"
    except Exception as e:
        print(f"Error saving signature file: {e}")
        return None

# Database migration to add email_address and reminder_sent columns
def migrate_email_columns():
    """Add email_address and reminder_sent columns to requests table if they don't exist"""
    connection = get_db_connection()
    if not connection:
        return
    
    try:
        cursor = connection.cursor()
        # Check if email_address column exists
        cursor.execute("""
            SELECT COLUMN_NAME 
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = 'inventory' 
            AND TABLE_NAME = 'requests' 
            AND COLUMN_NAME = 'email_address'
        """)
        result = cursor.fetchone()
        
        if not result:
            # Add email_address column
            cursor.execute("""
                ALTER TABLE requests 
                ADD COLUMN email_address VARCHAR(255)
            """)
            connection.commit()
            print("email_address column added to requests table")
        else:
            print("email_address column already exists")
        
        # Check if reminder_sent column exists
        cursor.execute("""
            SELECT COLUMN_NAME, DATA_TYPE
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = 'inventory' 
            AND TABLE_NAME = 'requests' 
            AND COLUMN_NAME = 'reminder_sent'
        """)
        result = cursor.fetchone()
        
        if not result:
            # Add reminder_sent column as INTEGER counter
            cursor.execute("""
                ALTER TABLE requests 
                ADD COLUMN reminder_sent INT DEFAULT 0
            """)
            connection.commit()
            print("reminder_sent column added to requests table (as counter)")
        elif result[1] in ('tinyint', 'boolean'):
            # Convert from boolean to integer counter
            cursor.execute("""
                ALTER TABLE requests 
                MODIFY COLUMN reminder_sent INT DEFAULT 0
            """)
            connection.commit()
            print("reminder_sent column converted to counter")
        else:
            print("reminder_sent column already exists as counter")
        
        # Check if last_reminder_date column exists
        cursor.execute("""
            SELECT COLUMN_NAME 
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = 'inventory' 
            AND TABLE_NAME = 'requests' 
            AND COLUMN_NAME = 'last_reminder_date'
        """)
        result = cursor.fetchone()
        
        if not result:
            # Add last_reminder_date column
            cursor.execute("""
                ALTER TABLE requests 
                ADD COLUMN last_reminder_date DATE
            """)
            connection.commit()
            print("last_reminder_date column added to requests table")
        else:
            print("last_reminder_date column already exists")
        
        # Check if purpose column exists
        cursor.execute("""
            SELECT COLUMN_NAME 
            FROM INFORMATION_SCHEMA.COLUMNS 
            WHERE TABLE_SCHEMA = 'inventory' 
            AND TABLE_NAME = 'requests' 
            AND COLUMN_NAME = 'purpose'
        """)
        result = cursor.fetchone()
        
        if not result:
            # Add purpose column
            cursor.execute("""
                ALTER TABLE requests 
                ADD COLUMN purpose TEXT
            """)
            connection.commit()
            print("purpose column added to requests table")
        else:
            print("purpose column already exists")
            
        cursor.close()
    except Exception as e:
        print(f"Email migration error: {e}")
    finally:
        connection.close()

# ============================================
# EMAIL SETUP - ONLY CHANGE THESE 2 LINES BELOW
# ============================================
# STEP 1: Type your Gmail address (the one that will SEND emails)
ADMIN_EMAIL = 'kennethbantugan02@gmail.com'  # <-- CHANGE THIS

# STEP 2: Get App Password from Google (takes 1 minute):
# 1. Go to: https://myaccount.google.com/apppasswords
# 2. Click "Select app" → Choose "Mail"
# 3. Click "Select device" → Choose "Other" → type "Inventory"
# 4. Click "Generate" and copy the 16-character password
# 5. Paste it below (it looks like: abcd efgh ijkl mnop)
ADMIN_PASSWORD = 'wpwc hvkh npkb psnc'  # <-- CHANGE THIS

# ============================================
# DON'T CHANGE ANYTHING BELOW THIS LINE
# ============================================
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USER = ADMIN_EMAIL
EMAIL_PASSWORD = ADMIN_PASSWORD

# Function to send reminder email via Gmail
def send_reminder_email(to_email, user_id, item_name, expected_return_date, days_late):
    """Send actual reminder email via Gmail SMTP"""
    try:
        print(f"DEBUG: Attempting to send email to {to_email}")
        print(f"DEBUG: Using sender: {EMAIL_USER}")
            
        msg = MIMEMultipart()
        msg['From'] = EMAIL_USER
        msg['To'] = to_email
        msg['Subject'] = f'Reminder: Overdue Item Return - {item_name}'
        
        body = f"""<html>
<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
    <h2 style="color: #ef4444;">Overdue Item Reminder</h2>
    <p>Dear {user_id},</p>
    <p>This is a reminder that the following item is overdue:</p>
    <table style="border-collapse: collapse; width: 100%; max-width: 500px;">
        <tr style="background-color: #f3f4f6;">
            <td style="padding: 10px; border: 1px solid #ddd;"><strong>Item Name:</strong></td>
            <td style="padding: 10px; border: 1px solid #ddd;">{item_name}</td>
        </tr>
        <tr>
            <td style="padding: 10px; border: 1px solid #ddd;"><strong>Expected Return Date:</strong></td>
            <td style="padding: 10px; border: 1px solid #ddd;">{expected_return_date}</td>
        </tr>
        <tr style="background-color: #f3f4f6;">
            <td style="padding: 10px; border: 1px solid #ddd;"><strong>Days Late:</strong></td>
            <td style="padding: 10px; border: 1px solid #ddd; color: #ef4444; font-weight: bold;">{days_late} days</td>
        </tr>
    </table>
    <p style="margin-top: 20px;">Please return this item as soon as possible to avoid any penalties.</p>
    <p style="margin-top: 30px; font-size: 0.9em; color: #6b7280;">
        This is an automated reminder from the Inventory Management System.<br>
        If you have already returned this item, please disregard this email.
    </p>
</body>
</html>"""
        
        msg.attach(MIMEText(body, 'html'))
        
        # Connect to Gmail SMTP server
        server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
        server.starttls()  # Enable TLS encryption
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        print(f"✓ Email sent successfully to {to_email} for item: {item_name}")
        return True
        
    except Exception as e:
        print(f"✗ Error sending email: {e}")
        return False

# Function to send reminders for selected request IDs
def check_and_send_reminders_for_selected(selected_ids):
    """Send reminder emails only for selected request IDs"""
    print(f"=== Sending reminders for {len(selected_ids)} selected items ===")
    print(f"DEBUG: Selected IDs: {selected_ids}")
    connection = get_db_connection()
    if not connection:
        print("ERROR: No database connection")
        return 0
    
    sent_count = 0
    try:
        cursor = connection.cursor(dictionary=True)
        
        # First, let's see what we got for these IDs (without email filter)
        format_strings = ','.join(['%s'] * len(selected_ids))
        cursor.execute(f"""
            SELECT id, user_id, item_name, expected_return_date, email_address, reminder_sent
            FROM requests 
            WHERE id IN ({format_strings})
        """, tuple(selected_ids))
        
        all_selected = cursor.fetchall()
        print(f"DEBUG: Found {len(all_selected)} total selected items:")
        for item in all_selected:
            print(f"  - ID {item['id']}: {item['item_name']}, email={item['email_address']}")
        
        # Get selected overdue items with email addresses
        cursor.execute(f"""
            SELECT id, user_id, item_name, expected_return_date, email_address, reminder_sent
            FROM requests 
            WHERE id IN ({format_strings})
            AND email_address IS NOT NULL
            AND email_address != ''
        """, tuple(selected_ids))
        
        selected_items = cursor.fetchall()
        print(f"DEBUG: Found {len(selected_items)} selected items WITH VALID email addresses")
        
        for item in selected_items:
            expected_date = item['expected_return_date']
            days_late = (datetime.now().date() - expected_date).days
            print(f"Sending reminder to {item['email_address']} for {item['item_name']} ({days_late} days late)")
            
            # Send email
            success = send_reminder_email(
                item['email_address'],
                item['user_id'],
                item['item_name'],
                expected_date.strftime('%Y-%m-%d'),
                days_late
            )
            if success:
                # Email sent successfully - count it
                sent_count += 1
                print(f"✓ Reminder sent to {item['email_address']}")
                
                # Try to update database (separate try-except so DB errors don't affect count)
                try:
                    today = datetime.now().date()
                    # Increment reminder counter and update last reminder date
                    cursor.execute("""
                        UPDATE requests 
                        SET reminder_sent = COALESCE(reminder_sent, 0) + 1,
                            last_reminder_date = %s
                        WHERE id = %s
                    """, (today, item['id']))
                    connection.commit()
                    print(f"  ✓ Database updated for request {item['id']}")
                except Exception as db_error:
                    # Log DB error but don't fail the email count
                    print(f"  ✗ Database update failed for request {item['id']}: {db_error}")
                    import traceback
                    traceback.print_exc()
                
                # Try to log the reminder (separate try-except)
                try:
                    cursor.execute("""
                        INSERT INTO reminder_logs 
                        (request_id, user_id, item_name, email_address, reminder_date, days_overdue, status)
                        VALUES (%s, %s, %s, %s, %s, %s, 'sent')
                    """, (item['id'], item['user_id'], item['item_name'], 
                          item['email_address'], datetime.now(), days_late))
                    connection.commit()
                    print(f"  ✓ Reminder logged for request {item['id']}")
                except Exception as log_error:
                    print(f"  ✗ Reminder log failed (table may not exist): {log_error}")
            else:
                print(f"✗ Failed to send reminder for {item['item_name']}")
        
        cursor.close()
        print(f"=== Reminders sent: {sent_count}/{len(selected_items)} ===")
        return sent_count
    except Exception as e:
        print(f"ERROR in check_and_send_reminders_for_selected: {e}")
        import traceback
        traceback.print_exc()
        return sent_count
    finally:
        connection.close()

# Function to check and send reminders for overdue items
def check_and_send_reminders():
    """Check for overdue items and send reminder emails"""
    print("=== Starting email reminder check ===")
    connection = get_db_connection()
    if not connection:
        print("ERROR: No database connection")
        return
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # First, let's see ALL overdue items (debug)
        cursor.execute("""
            SELECT id, user_id, item_name, expected_return_date, email_address, reminder_sent, status
            FROM requests 
            WHERE expected_return_date < CURDATE() 
            AND status != 'Returned'
        """)
        all_overdue = cursor.fetchall()
        print(f"DEBUG: Found {len(all_overdue)} total overdue items")
        for item in all_overdue:
            print(f"  - {item['item_name']}: email={item['email_address']}, reminded={item['reminder_sent']}, status={item['status']}")
        
        # Get overdue items that have email addresses and haven't been reminded
        cursor.execute("""
            SELECT id, user_id, item_name, expected_return_date, email_address, reminder_sent
            FROM requests 
            WHERE expected_return_date < CURDATE() 
            AND status != 'Returned' 
            AND request_type != 'return'
            AND email_address IS NOT NULL
            AND email_address != ''
            AND (reminder_sent IS NULL OR reminder_sent = FALSE)
        """)
        
        overdue_items = cursor.fetchall()
        print(f"DEBUG: Found {len(overdue_items)} items ready for email reminders")
        
        if len(overdue_items) == 0:
            print("WARNING: No overdue items with email addresses found")
            print("Make sure:")
            print("  1. You have overdue items (expected_return_date is in the past)")
            print("  2. Those items have email_address filled in")
            print("  3. Those items haven't already been reminded (reminder_sent = false)")
        
        for item in overdue_items:
            expected_date = item['expected_return_date']
            days_late = (datetime.now().date() - expected_date).days
            print(f"Sending reminder to {item['email_address']} for {item['item_name']} ({days_late} days late)")
            
            # Send email
            success = send_reminder_email(
                item['email_address'],
                item['user_id'],
                item['item_name'],
                expected_date.strftime('%Y-%m-%d'),
                days_late
            )
            if success:
                # Mark reminder as sent
                cursor.execute("""
                    UPDATE requests 
                    SET reminder_sent = TRUE 
                    WHERE id = %s
                """, (item['id'],))
                connection.commit()
                print(f"✓ Reminder marked as sent for {item['item_name']}")
            else:
                print(f"✗ Failed to send reminder for {item['item_name']}")
        
        cursor.close()
        print("=== Email reminder check complete ===")
    except Exception as e:
        print(f"ERROR in check_and_send_reminders: {e}")
        import traceback
        traceback.print_exc()
    finally:
        connection.close()

# ============================================
# AUTOMATED REMINDER SYSTEM
# ============================================

# Initialize the background scheduler
scheduler = BackgroundScheduler()

# Configuration for automated reminders
REMINDER_SETTINGS = {
    'enabled': True,
    'daily_check_time': '09:00',  # Time to check and send reminders (24-hour format)
    'reminder_frequency_days': 1,  # Send reminders every X days
    'max_reminders': 10,  # Maximum number of reminders to send per item
    'test_mode': False  # SET TO FALSE for production - runs every 2 minutes when True
}

def check_and_send_automated_reminders():
    """
    Automated function that runs daily to check for overdue items
    and send reminder emails. Sends reminders until items are returned.
    """
    if not REMINDER_SETTINGS['enabled']:
        print("=== Automated reminders are disabled ===")
        return
    
    print(f"=== Starting automated reminder check at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")
    
    connection = get_db_connection()
    if not connection:
        print("ERROR: No database connection for automated reminders")
        return
    
    try:
        cursor = connection.cursor(dictionary=True)
        today = datetime.now().date()
        
        # Query for overdue items that need reminders
        # Conditions:
        # 1. Expected return date has passed (<= today)
        # 2. Status is not 'Returned'
        # 3. Has valid email address
        # 4. Either never reminded OR last reminder was X days ago
        # 5. Haven't exceeded max reminder count
        
        frequency_days = REMINDER_SETTINGS['reminder_frequency_days']
        max_reminders = REMINDER_SETTINGS['max_reminders']
        
        cursor.execute("""
            SELECT id, user_id, user_name, item_name, expected_return_date, 
                   email_address, reminder_sent, last_reminder_date, status
            FROM requests 
            WHERE expected_return_date <= CURDATE()
            AND status != 'Returned'
            AND request_type != 'return'
            AND email_address IS NOT NULL
            AND email_address != ''
            AND COALESCE(reminder_sent, 0) < %s
            AND (
                last_reminder_date IS NULL 
                OR last_reminder_date <= DATE_SUB(CURDATE(), INTERVAL %s DAY)
            )
            ORDER BY expected_return_date ASC
        """, (max_reminders, frequency_days))
        
        overdue_items = cursor.fetchall()
        print(f"DEBUG: Found {len(overdue_items)} items needing automated reminders")
        
        sent_count = 0
        failed_count = 0
        
        for item in overdue_items:
            try:
                expected_date = item['expected_return_date']
                days_overdue = (today - expected_date).days if expected_date else 0
                
                print(f"Processing reminder for: {item['item_name']} ({item['user_id']}) - {days_overdue} days overdue")
                
                # Send the reminder email
                success = send_reminder_email(
                    item['email_address'],
                    item['user_id'],
                    item['item_name'],
                    expected_date.strftime('%Y-%m-%d') if expected_date else 'N/A',
                    days_overdue
                )
                
                if success:
                    # Update reminder tracking in requests table
                    new_count = (item['reminder_sent'] or 0) + 1
                    try:
                        cursor.execute("""
                            UPDATE requests 
                            SET reminder_sent = %s,
                                last_reminder_date = %s
                            WHERE id = %s
                        """, (new_count, today, item['id']))
                        connection.commit()
                        print(f"  ✓ Database updated for request {item['id']}")
                    except Exception as db_error:
                        print(f"  ✗ Database update failed: {db_error}")
                    
                    # Log the reminder (separate commit)
                    try:
                        cursor.execute("""
                            INSERT INTO reminder_logs 
                            (request_id, user_id, item_name, email_address, reminder_date, days_overdue, status)
                            VALUES (%s, %s, %s, %s, %s, %s, 'sent')
                        """, (item['id'], item['user_id'], item['item_name'], 
                              item['email_address'], datetime.now(), days_overdue))
                        connection.commit()
                        print(f"  ✓ Reminder logged")
                    except Exception as log_error:
                        print(f"  ✗ Reminder log failed: {log_error}")
                    
                    sent_count += 1
                    print(f"✓ Reminder #{new_count} sent to {item['email_address']} for {item['item_name']}")
                else:
                    # Log failed reminder
                    cursor.execute("""
                        INSERT INTO reminder_logs 
                        (request_id, user_id, item_name, email_address, reminder_date, days_overdue, status, error_message)
                        VALUES (%s, %s, %s, %s, %s, %s, 'failed', 'Email sending failed')
                    """, (item['id'], item['user_id'], item['item_name'], 
                          item['email_address'], datetime.now(), days_overdue))
                    connection.commit()
                    failed_count += 1
                    print(f"✗ Failed to send reminder for {item['item_name']}")
                    
            except Exception as item_error:
                print(f"✗ Error processing item {item.get('id', 'unknown')}: {item_error}")
                failed_count += 1
                continue
        
        cursor.close()
        print(f"=== Automated reminder check complete: {sent_count} sent, {failed_count} failed ===")
        
    except Exception as e:
        print(f"ERROR in automated reminder check: {e}")
        import traceback
        traceback.print_exc()
    finally:
        connection.close()

def start_reminder_scheduler():
    """Start the background scheduler for automated reminders"""
    try:
        if not scheduler.running:
            if REMINDER_SETTINGS.get('test_mode', False):
                # Test mode: run every 2 minutes
                from apscheduler.triggers.interval import IntervalTrigger
                scheduler.add_job(
                    func=check_and_send_automated_reminders,
                    trigger=IntervalTrigger(minutes=2),
                    id='test_reminder_check',
                    name='Test Mode - Every 2 Minutes',
                    replace_existing=True
                )
                scheduler.start()
                print("=== TEST MODE: Automated reminder scheduler started (every 2 minutes) ===")
            else:
                # Schedule daily check at configured time
                hour, minute = REMINDER_SETTINGS['daily_check_time'].split(':')
                scheduler.add_job(
                    func=check_and_send_automated_reminders,
                    trigger=CronTrigger(hour=int(hour), minute=int(minute)),
                    id='daily_reminder_check',
                    name='Daily Automated Reminder Check',
                    replace_existing=True
                )
                scheduler.start()
                print(f"=== Automated reminder scheduler started (daily at {REMINDER_SETTINGS['daily_check_time']}) ===")
        else:
            print("=== Scheduler already running ===")
    except Exception as e:
        print(f"ERROR starting reminder scheduler: {e}")
        import traceback
        traceback.print_exc()

def stop_reminder_scheduler():
    """Stop the background scheduler"""
    try:
        if scheduler.running:
            scheduler.shutdown()
            print("=== Automated reminder scheduler stopped ===")
    except Exception as e:
        print(f"ERROR stopping reminder scheduler: {e}")

# Start the scheduler when the app starts
start_reminder_scheduler()

# ============================================
# END AUTOMATED REMINDER SYSTEM
# ============================================

# Run migrations on startup
migrate_signature_column()
migrate_email_columns()

# Login required decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password'].encode('utf-8')
        
        connection = get_db_connection()
        if not connection:
            flash('Database connection failed. Please try again.', 'danger')
            return render_template('login.html')
        
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
            
            if user and password.decode('utf-8') == user['password']:
                session['user_id'] = user['id']
                session['username'] = user['username']
                session['full_name'] = user.get('full_name') or user['username']
                session['role'] = user['role']
                flash('Login successful!', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash('Invalid username or password', 'danger')
        except Exception as e:
            flash(f'Database error: {str(e)}', 'danger')
        finally:
            cursor.close() 
            connection.close()
    
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    connection = get_db_connection()
    if not connection:
        return render_template('dashboard.html', hardware_count=0, software_count=0, status_data=[])
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get hardware vs software total quantities
        cursor.execute("""
            SELECT 
                SUM(CASE WHEN LOWER(allocation) = 'hardware' THEN quantity ELSE 0 END) as hardware_count,
                SUM(CASE WHEN LOWER(allocation) = 'software' THEN quantity ELSE 0 END) as software_count
            FROM inventory
        """)
        result = cursor.fetchone()
        hardware_count = result['hardware_count'] or 0
        software_count = result['software_count'] or 0
        
        # Get status distribution data for pie chart
        cursor.execute("""
            SELECT 
                CASE 
                    WHEN remarks IS NULL OR remarks = '' THEN 'No Status'
                    ELSE remarks 
                END as status_name,
                SUM(quantity) as total_quantity
            FROM inventory 
            GROUP BY 
                CASE 
                    WHEN remarks IS NULL OR remarks = '' THEN 'No Status'
                    ELSE remarks 
                END
            ORDER BY total_quantity DESC
        """)
        status_results = cursor.fetchall()
        
        # Format data for chart
        status_data = []
        for row in status_results:
            status_data.append({
                'status': row['status_name'],
                'quantity': row['total_quantity']
            })
        
        # Get recent activity (last 10 updated items)
        cursor.execute("""
            SELECT 
                item_name,
                item_type,
                remarks as status,
                location,
                updated_at
            FROM inventory 
            ORDER BY updated_at DESC
            LIMIT 10
        """)
        recent_activities = cursor.fetchall()
        
        # Fetch all requests except returned ones
        cursor.execute("""
            SELECT *, 
                   CASE 
                       WHEN expected_return_date < CURDATE() AND status != 'Returned' THEN 'Late'
                       ELSE status 
                   END as display_status
            FROM requests 
            WHERE status != 'Returned' AND request_type != 'return'
            ORDER BY created_at DESC
            LIMIT 5
        """)
        my_requests = cursor.fetchall()
        
    except Exception as e:
        print(f"Dashboard error: {e}")
        hardware_count = 0
        software_count = 0
        status_data = []
        recent_activities = []
        my_requests = []
    finally:
        cursor.close()
        connection.close()
    
    return render_template('dashboard.html', hardware_count=hardware_count, software_count=software_count, status_data=status_data, recent_activities=recent_activities, my_requests=my_requests)

@app.route('/notifications')
@login_required
def notifications():
    edit_mode = request.args.get('edit_mode', '')
    user_filter = request.args.get('user_filter', '')
    connection = get_db_connection()
    overdue_requests = []
    late_return_alerts = []
    late_returns = []
    
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Get all overdue requests with details
            cursor.execute("""
                SELECT id, user_id, user_name, originating_dept, receiving_dept, item_name, item_type, 
                       quantity, date_of_request, expected_return_date, notes, email_address, 
                       reminder_sent, last_reminder_date
                FROM requests 
                WHERE expected_return_date < CURDATE() AND status != 'Returned' AND request_type != 'return'
                ORDER BY expected_return_date ASC
            """)
            requests_data = cursor.fetchall()
            
            # Calculate days overdue for each request
            from datetime import datetime
            current_date = datetime.now().date()
            
            for req in requests_data:
                expected_date = req['expected_return_date']
                if expected_date:
                    days_overdue = (current_date - expected_date).days
                    req['days_overdue'] = days_overdue
                    overdue_requests.append(req)
            
            # Get users with 5+ late returns from Late Return History
            # A late return is when actual return date (created_at) > expected_return_date
            cursor.execute("""
                SELECT 
                    user_id,
                    user_name,
                    COUNT(*) as overdue_count,
                    SUM(GREATEST(0, DATEDIFF(created_at, expected_return_date))) as total_days_overdue
                FROM requests
                WHERE request_type = 'return'
                    AND status = 'Returned'
                    AND expected_return_date IS NOT NULL
                    AND created_at > expected_return_date
                GROUP BY user_id, user_name
                HAVING COUNT(*) >= 5
                ORDER BY overdue_count DESC
            """)
            late_return_alerts = cursor.fetchall()
            
            # Get late returns data for notifications page
            # Filter by user if user_filter is provided
            late_returns_query = """
                SELECT 
                    id,
                    user_id,
                    user_name,
                    receiving_dept as department,
                    item_name,
                    expected_return_date,
                    GREATEST(0, DATEDIFF(created_at, expected_return_date)) as days_overdue
                FROM requests
                WHERE request_type = 'return'
                    AND status = 'Returned'
                    AND expected_return_date IS NOT NULL
                    AND created_at > expected_return_date
            """
            if user_filter:
                late_returns_query += " AND user_id = %s"
                cursor.execute(late_returns_query + " ORDER BY days_overdue DESC", (user_filter,))
            else:
                cursor.execute(late_returns_query + " ORDER BY days_overdue DESC")
            late_returns = cursor.fetchall()
            
            cursor.close()
            connection.close()
        except Exception as e:
            print(f"Notifications error: {e}")
    
    return render_template('notifications.html', overdue_requests=overdue_requests, late_return_alerts=late_return_alerts, late_returns=late_returns, edit_mode=edit_mode, user_filter=user_filter)

@app.route('/delete_user_late_returns/<user_id>')
@login_required
def delete_user_late_returns(user_id):
    """Delete all late return records for a specific user"""
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('notifications'))
    
    try:
        cursor = connection.cursor()
        
        # Delete late return records for this user
        # Late returns are: request_type='return', status='Returned', created_at > expected_return_date
        cursor.execute("""
            DELETE FROM requests
            WHERE user_id = %s
                AND request_type = 'return'
                AND status = 'Returned'
                AND expected_return_date IS NOT NULL
                AND created_at > expected_return_date
        """, (user_id,))
        
        deleted_count = cursor.rowcount
        connection.commit()
        cursor.close()
        connection.close()
        
        flash(f'Successfully deleted {deleted_count} late return record(s) for user {user_id}.', 'success')
    except Exception as e:
        flash(f'Error deleting late returns: {str(e)}', 'danger')
    
    return redirect(url_for('notifications', edit_mode='true'))

@app.route('/delete_all_late_returns')
@login_required
def delete_all_late_returns():
    """Delete ALL late return records from the system"""
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('notifications'))
    
    try:
        cursor = connection.cursor()
        
        # Delete all late return records
        cursor.execute("""
            DELETE FROM requests
            WHERE request_type = 'return'
                AND status = 'Returned'
                AND expected_return_date IS NOT NULL
                AND created_at > expected_return_date
        """)
        
        deleted_count = cursor.rowcount
        connection.commit()
        cursor.close()
        connection.close()
        
        flash(f'Successfully deleted {deleted_count} late return record(s) from the system.', 'success')
    except Exception as e:
        flash(f'Error deleting late returns: {str(e)}', 'danger')
    
    return redirect(url_for('notifications'))

@app.route('/reports')
@login_required
def reports():
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('dashboard'))
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Debug: Check all return requests
        cursor.execute("""
            SELECT user_id, request_type, status, expected_return_date, created_at, item_name 
            FROM requests 
            WHERE request_type = 'return'
            ORDER BY created_at DESC
            LIMIT 5
        """)
        debug_returns = cursor.fetchall()
        
        # Debug: Check ALL borrow requests (not filtered by user)
        cursor.execute("""
            SELECT user_id, request_type, status, expected_return_date, item_name 
            FROM requests 
            WHERE request_type = 'borrowed'
            LIMIT 5
        """)
        all_borrows = cursor.fetchall()
        
        # Debug: Check borrow requests for same user
        cursor.execute("""
            SELECT user_id, request_type, status, expected_return_date, item_name 
            FROM requests 
            WHERE request_type = 'borrowed' AND user_id = %s
            LIMIT 5
        """, (debug_returns[0]['user_id'] if debug_returns else '12345',))
        debug_borrows = cursor.fetchall()
        
        print(f"DEBUG: Return requests: {debug_returns}")
        print(f"DEBUG: Borrow requests: {debug_borrows}")
        
        # Get individual overdue items that were returned late
        cursor.execute("""
            SELECT 
                id,
                user_id,
                user_name,
                receiving_dept as department,
                item_name,
                expected_return_date,
                GREATEST(0, DATEDIFF(created_at, expected_return_date)) as days_overdue
            FROM requests
            WHERE request_type = 'return'
                AND status = 'Returned'
                AND expected_return_date IS NOT NULL
                AND created_at > expected_return_date
            ORDER BY days_overdue DESC
        """)
        late_returns = cursor.fetchall()
        
        # Get currently overdue requests (for notifications section)
        cursor.execute("""
            SELECT 
                id,
                user_id,
                user_name,
                item_name,
                item_type,
                quantity,
                expected_return_date,
                email_address,
                reminder_sent,
                last_reminder_date,
                DATEDIFF(CURDATE(), expected_return_date) as days_overdue
            FROM requests
            WHERE expected_return_date < CURDATE() 
                AND status != 'Returned' 
                AND request_type != 'return'
                AND expected_return_date IS NOT NULL
            ORDER BY days_overdue DESC
        """)
        overdue_requests = cursor.fetchall()
        
        # Get users with 5+ currently overdue items
        cursor.execute("""
            SELECT 
                user_id,
                COUNT(*) as overdue_count,
                SUM(DATEDIFF(CURDATE(), expected_return_date)) as total_days_overdue
            FROM requests
            WHERE expected_return_date < CURDATE() 
                AND status != 'Returned' 
                AND request_type != 'return'
                AND expected_return_date IS NOT NULL
            GROUP BY user_id
            HAVING COUNT(*) >= 5
        """)
        late_return_alerts = cursor.fetchall()
        
        cursor.close()
        connection.close()
        
        return render_template('reports.html', 
                             late_returns=late_returns, 
                             overdue_requests=overdue_requests,
                             late_return_alerts=late_return_alerts)
    except Exception as e:
        flash(f'Error loading reports: {str(e)}', 'danger')
        return redirect(url_for('dashboard'))

@app.route('/send_reminders', methods=['POST'])
@login_required
def send_reminders():
    """Manual trigger to send email reminders for selected overdue items"""
    try:
        # Get selected request IDs from form
        selected_ids = request.form.getlist('selected_requests')
        
        if not selected_ids:
            flash('No items selected. Please select at least one overdue request.', 'warning')
            return redirect(url_for('notifications'))
        
        # Send reminders only for selected IDs
        sent_count = check_and_send_reminders_for_selected(selected_ids)
        
        if sent_count > 0:
            flash(f'Email reminders sent to {sent_count} user(s)!', 'success')
        else:
            flash('No reminders were sent. Selected items may not have email addresses.', 'warning')
    except Exception as e:
        flash(f'Error sending reminders: {str(e)}', 'danger')
    
    return redirect(url_for('notifications'))

@app.route('/inventory')
@login_required
def inventory():
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed. Please try again.', 'danger')
        return render_template('inventory.html', items=[], item_types=[])
    
    # Get filter parameters
    filter_field = request.args.get('filter_field', '')
    filter_value = request.args.get('filter_value', '')
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Fetch all unique item types for dropdown
        cursor.execute("SELECT DISTINCT item_type FROM inventory WHERE item_type IS NOT NULL AND item_type != '' ORDER BY item_type")
        item_types_result = cursor.fetchall()
        db_item_types = [row['item_type'] for row in item_types_result]
        
        # Default item types to always show as suggestions
        default_item_types = [
            'AC remote', 'cable', 'charger', 'extension', 
            'Laptop', 'Laptop Bag', 'Mouse'
        ]
        
        # Merge default types with database types (remove duplicates)
        item_types = list(dict.fromkeys(default_item_types + db_item_types))
        
        # Build query based on filters
        if filter_value:
            if filter_field and filter_field != '':
                if filter_field == 'remarks':
                    # Exact match for remarks
                    cursor.execute(
                        "SELECT * FROM inventory WHERE remarks = %s ORDER BY id DESC",
                        (filter_value,)
                    )
                else:
                    # Partial match for specific field
                    search_pattern = f"%{filter_value}%"
                    cursor.execute(
                        f"SELECT * FROM inventory WHERE {filter_field} LIKE %s ORDER BY id DESC",
                        (search_pattern,)
                    )
            else:
                # Universal search across ALL fields when no specific field selected
                search_pattern = f"%{filter_value}%"
                cursor.execute("""
                    SELECT * FROM inventory 
                    WHERE (CAST(id AS CHAR) LIKE %s OR item_name LIKE %s OR item_type LIKE %s OR 
                           CAST(quantity AS CHAR) LIKE %s OR location LIKE %s OR serial_number LIKE %s OR 
                           asset_number LIKE %s OR allocation LIKE %s OR remarks LIKE %s) 
                    AND quantity > 0 
                    ORDER BY id DESC
                """, (search_pattern, search_pattern, search_pattern, search_pattern, 
                      search_pattern, search_pattern, search_pattern, search_pattern, search_pattern))
        else:
            cursor.execute("SELECT * FROM inventory WHERE quantity > 0 ORDER BY id DESC")
        
        items = cursor.fetchall()
    except Exception as e:
        flash(f'Database error: {str(e)}', 'danger')
        items = []
        item_types = []
    finally:
        cursor.close()
        connection.close()
    
    return render_template('inventory.html', items=items, item_types=item_types)

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed. Please try again.', 'danger')
        return render_template('settings.html', user=None)
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_profile':
            username = request.form['username']
            full_name = request.form['full_name']
            department = request.form['department']
            position = request.form['position']
            email = request.form['email']
            
            try:
                cursor = connection.cursor(dictionary=True)
                
                # Check if username is already taken by another user
                cursor.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, session['user_id']))
                existing_user = cursor.fetchone()
                
                if existing_user:
                    flash(f'Username "{username}" is already taken. Please choose a different username.', 'danger')
                    cursor.close()
                    connection.close()
                    return redirect(url_for('settings'))
                
                # Try to update full profile
                try:
                    cursor.execute("""
                        UPDATE users 
                        SET username = %s, full_name = %s, department = %s, position = %s, email = %s 
                        WHERE id = %s
                    """, (username, full_name, department, position, email, session['user_id']))
                    connection.commit()
                    
                    # Update session with new username
                    session['username'] = username
                    flash('Profile updated successfully!', 'success')
                except Exception as col_error:
                    # If extended columns don't exist, try updating just username with a fresh cursor
                    cursor.close()
                    cursor = connection.cursor()
                    cursor.execute("UPDATE users SET username = %s WHERE id = %s", (username, session['user_id']))
                    connection.commit()
                    session['username'] = username
                    flash('Username updated. Note: Extended profile fields may not be configured in database.', 'warning')
                    print(f"Column error (expected if columns don't exist): {col_error}")
                    
            except Exception as e:
                flash(f'Error updating profile: {str(e)}', 'danger')
                print(f"Profile update error: {e}")
            finally:
                cursor.close()
                connection.close()
            
            return redirect(url_for('settings'))
        
        elif action == 'change_password':
            current_password = request.form['current_password']
            new_password = request.form['new_password']
            confirm_password = request.form['confirm_password']
            
            if new_password != confirm_password:
                flash('New password and confirm password do not match.', 'danger')
                return redirect(url_for('settings'))
            
            try:
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
                user = cursor.fetchone()
                
                if user and user['password'] == current_password:
                    cursor.execute("UPDATE users SET password = %s WHERE id = %s", (new_password, session['user_id']))
                    connection.commit()
                    flash('Password changed successfully!', 'success')
                else:
                    flash('Current password is incorrect.', 'danger')
                    
            except Exception as e:
                flash('Error changing password. Please try again.', 'danger')
            finally:
                cursor.close()
                connection.close()
            
            return redirect(url_for('settings'))
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT username, full_name, department, position, email, role FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
    except Exception as e:
        flash(f'Database error: {str(e)}', 'danger')
        user = None
    finally:
        cursor.close()
        connection.close()
    
    return render_template('settings.html', user=user)

@app.route('/add_item', methods=['GET', 'POST'])
@login_required
def add_item():
    if request.method == 'POST':
        item_name = request.form['item_name']
        item_type = request.form.get('item_type')
        quantity = request.form.get('quantity', 1)
        location = request.form.get('location')
        serial_number = request.form.get('serial_number')
        asset_number = request.form.get('asset_number')
        allocation = request.form.get('allocation')
        remarks = request.form.get('remarks')
        
        connection = get_db_connection()
        if not connection:
            flash('Database connection failed.', 'danger')
            return redirect(url_for('inventory'))
        
        try:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO inventory (item_name, item_type, quantity, location, serial_number, asset_number, allocation, remarks)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (item_name, item_type, quantity, location, serial_number, asset_number, allocation, remarks))
            connection.commit()
            flash('Item added successfully!', 'success')
        except Exception as e:
            flash(f'Error adding item: {str(e)}', 'danger')
        finally:
            cursor.close()
            connection.close()
        
        return redirect(url_for('inventory'))
    
    # Fetch existing suggestions for autocomplete
    connection = get_db_connection()
    item_names = []
    locations = []
    
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Fetch unique item names
            cursor.execute("SELECT DISTINCT item_name FROM inventory WHERE item_name IS NOT NULL AND item_name != '' ORDER BY item_name")
            item_names_result = cursor.fetchall()
            item_names = [row['item_name'] for row in item_names_result]
            
            # Fetch unique locations
            cursor.execute("SELECT DISTINCT location FROM inventory WHERE location IS NOT NULL AND location != '' ORDER BY location")
            locations_result = cursor.fetchall()
            locations = [row['location'] for row in locations_result]
            
            cursor.close()
        except Exception as e:
            print(f"Error fetching suggestions: {e}")
        finally:
            connection.close()
    
    return render_template('add_item.html', item_names=item_names, locations=locations)

@app.route('/edit_item/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_item(id):
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('inventory'))
    
    if request.method == 'POST':
        item_name = request.form['item_name']
        item_type = request.form.get('item_type')
        quantity = request.form.get('quantity', 1)
        location = request.form.get('location')
        serial_number = request.form.get('serial_number')
        asset_number = request.form.get('asset_number')
        allocation = request.form.get('allocation')
        remarks = request.form.get('remarks')
        
        try:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE inventory 
                SET item_name = %s, item_type = %s, quantity = %s, location = %s, serial_number = %s, asset_number = %s, allocation = %s, remarks = %s
                WHERE id = %s
            """, (item_name, item_type, quantity, location, serial_number, asset_number, allocation, remarks, id))
            connection.commit()
            flash('Item updated successfully!', 'success')
        except Exception as e:
            flash(f'Error updating item: {str(e)}', 'danger')
        finally:
            cursor.close()
            connection.close()
        
        return redirect(url_for('inventory'))
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM inventory WHERE id = %s", (id,))
        item = cursor.fetchone()
    except Exception as e:
        flash(f'Database error: {str(e)}', 'danger')
        return redirect(url_for('inventory'))
    finally:
        cursor.close()
        connection.close()
    
    if not item:
        flash('Item not found.', 'danger')
        return redirect(url_for('inventory'))
    
    return render_template('edit_item.html', item=item)

@app.route('/delete_item/<int:id>', methods=['POST'])
@login_required
def delete_item(id):
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('inventory'))
    
    try:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM inventory WHERE id = %s", (id,))
        connection.commit()
        flash('Item deleted successfully!', 'success')
    except Exception as e:
        flash(f'Error deleting item: {str(e)}', 'danger')
    finally:
        cursor.close()
        connection.close()
    
    return redirect(url_for('inventory'))

@app.route('/request_area', methods=['GET', 'POST'])
@login_required
def request_area():
    connection = get_db_connection()
    requests_list = []
    source_departments = []
    idle_items_by_dept = {}
    
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Fetch all requests except returned ones
            cursor.execute("""
                SELECT *, 
                       CASE 
                           WHEN expected_return_date < CURDATE() AND status != 'Returned' THEN 'Late'
                           ELSE status 
                       END as display_status
                FROM requests 
                WHERE status != 'Returned' AND request_type != 'return'
                ORDER BY created_at DESC
            """,)
            requests_list = cursor.fetchall()
            
            # Fetch unique departments from idle inventory items
            cursor.execute("""
                SELECT DISTINCT location as department 
                FROM inventory 
                WHERE LOWER(remarks) = 'idle' 
                AND location IS NOT NULL 
                AND location != ''
                AND quantity > 0
                ORDER BY location
            """)
            source_departments = [row['department'] for row in cursor.fetchall()]
            
            # Fetch idle items grouped by department
            cursor.execute("""
                SELECT location as department, item_name, item_type, quantity
                FROM inventory 
                WHERE LOWER(remarks) = 'idle' 
                AND location IS NOT NULL 
                AND location != ''
                AND quantity > 0
                ORDER BY location, item_name
            """)
            idle_items = cursor.fetchall()
            
            # Group items by department
            for item in idle_items:
                dept = item['department']
                if dept not in idle_items_by_dept:
                    idle_items_by_dept[dept] = []
                idle_items_by_dept[dept].append({
                    'item_name': item['item_name'],
                    'item_type': item['item_type'],
                    'quantity': item['quantity']
                })
            
            cursor.close()
        except Exception as e:
            print(f"Error fetching data: {e}")
        finally:
            connection.close()
    
    if request.method == 'POST':
        # Get form data
        user_id = request.form.get('user_id')
        user_name = request.form.get('user_name')
        receiving_dept = request.form.get('receiving_dept')
        request_type = request.form.get('request_type')
        date_of_request = request.form.get('date_of_request')
        expected_return_date = request.form.get('expected_return_date')
        purpose = request.form.get('purpose')
        notes = request.form.get('notes')
        signature_data = request.form.get('signature_data')
        email_address = request.form.get('email_address')
        
        # Debug: Print form data received
        print(f"DEBUG - Form data received:")
        print(f"  user_id: {user_id}")
        print(f"  user_name: {user_name}")
        print(f"  email_address: {email_address}")
        print(f"  All form fields: {dict(request.form)}")
        
        # Get arrays of item data for multiple items (including different departments per item)
        originating_depts = request.form.getlist('originating_dept[]')
        item_names = request.form.getlist('item_name[]')
        item_types = request.form.getlist('item_type[]')
        quantities = request.form.getlist('quantity[]')
        
        # Save signature as file and get path
        signature_path = save_signature_file(signature_data)
        
        connection = get_db_connection()
        if not connection:
            flash('Database connection error', 'error')
            return redirect(url_for('request_area'))
        
        try:
            cursor = connection.cursor()
            success_count = 0
            failed_items = []
            
            # Process each item in the request
            for i in range(len(item_names)):
                originating_dept = originating_depts[i] if i < len(originating_depts) else None
                item_name = item_names[i] if i < len(item_names) else None
                item_type = item_types[i] if i < len(item_types) else None
                quantity = quantities[i] if i < len(quantities) else None
                
                if not originating_dept or not item_name or not item_type or not quantity:
                    continue
                
                try:
                    # Insert the request for this item
                    cursor.execute("""
                        INSERT INTO requests 
                        (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, quantity, 
                         request_type, date_of_request, expected_return_date, purpose, notes, status, signature, email_address, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    """, (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, quantity,
                          request_type, date_of_request, expected_return_date, purpose, notes, 'Pending', signature_path, email_address))
                    
                    # Subtract quantity from inventory for borrow/request types
                    if request_type in ['borrowed', 'request', 'Request New Item']:
                        cursor.execute("""
                            UPDATE inventory 
                            SET quantity = quantity - %s
                            WHERE item_name = %s 
                            AND item_type = %s 
                            AND location = %s
                            AND quantity >= %s
                        """, (quantity, item_name, item_type, originating_dept, quantity))
                        
                        rows_updated = cursor.rowcount
                        
                        if rows_updated == 0:
                            failed_items.append(f"{item_name} ({item_type}) from {originating_dept} - Insufficient quantity")
                            # Rollback this specific item
                            connection.rollback()
                            continue
                        else:
                            success_count += 1
                    elif request_type == 'return':
                        cursor.execute("""
                            UPDATE inventory 
                            SET quantity = quantity + %s
                            WHERE item_name = %s 
                            AND item_type = %s 
                            AND location = %s
                        """, (quantity, item_name, item_type, originating_dept))
                        success_count += 1
                    
                    connection.commit()
                    
                except Exception as item_error:
                    failed_items.append(f"{item_name} ({item_type}) from {originating_dept} - Error: {str(item_error)}")
                    connection.rollback()
                    continue
            
            if success_count > 0:
                if failed_items:
                    flash(f'Successfully requested {success_count} item(s). Failed: {', '.join(failed_items)}', 'warning')
                else:
                    flash(f'Successfully submitted request for {success_count} item(s)!', 'success')
            else:
                if failed_items:
                    flash(f'All items failed: {', '.join(failed_items)}', 'danger')
                else:
                    flash('No items were processed.', 'warning')
                    
        except Exception as e:
            connection.rollback()
            flash(f'Error submitting request: {str(e)}', 'danger')
            print(f"Request submission error: {e}")
        finally:
            cursor.close()
            connection.close()
        
        return redirect(url_for('request_area'))
    
    return render_template('request_area.html', requests=requests_list, source_departments=source_departments, idle_items_by_dept=idle_items_by_dept)

@app.route('/return-list')
@login_required
def return_list():
    """Dedicated page for viewing and managing return list"""
    connection = get_db_connection()
    requests_list = []
    
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Fetch all requests except returned ones (same as request_area)
            cursor.execute("""
                SELECT *, 
                       CASE 
                           WHEN expected_return_date < CURDATE() AND status != 'Returned' THEN 'Late'
                           ELSE status 
                       END as display_status
                FROM requests 
                WHERE status != 'Returned' AND request_type != 'return'
                ORDER BY created_at DESC
            """,)
            requests_list = cursor.fetchall()
            
            cursor.close()
        except Exception as e:
            print(f"Error fetching return list: {e}")
        finally:
            connection.close()
    
    return render_template('return_list.html', requests=requests_list)

@app.route('/delete_request/<int:id>')
@login_required
def delete_request(id):
    next_page = request.args.get('next', 'request_area')
    edit_mode = request.args.get('edit_mode', '')
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        if edit_mode:
            return redirect(url_for(next_page, edit_mode=edit_mode))
        return redirect(url_for(next_page))
    
    try:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM requests WHERE id = %s", (id,))
        connection.commit()
        flash('Request deleted successfully!', 'success')
    except Exception as e:
        flash(f'Error deleting request: {str(e)}', 'danger')
        print(f"Delete request error: {e}")
    finally:
        cursor.close()
        connection.close()
    
    # Preserve edit_mode when redirecting back to notifications
    if edit_mode:
        return redirect(url_for(next_page, edit_mode=edit_mode))
    return redirect(url_for(next_page))

@app.route('/edit_request/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_request(id):
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('request_area'))
    
    if request.method == 'POST':
        user_id = request.form.get('user_id')
        originating_dept = request.form.get('originating_dept')
        receiving_dept = request.form.get('receiving_dept')
        item_name = request.form.get('item_name')
        item_type = request.form.get('item_type')
        return_quantity = int(request.form.get('quantity'))
        request_type = request.form.get('request_type')
        date_of_request = request.form.get('date_of_request')
        expected_return_date = request.form.get('expected_return_date')
        notes = request.form.get('notes')
        signature_data = request.form.get('signature_data')
        
        try:
            cursor = connection.cursor(dictionary=True)
            
            # Fetch the original request to get original quantity
            cursor.execute("SELECT * FROM requests WHERE id = %s", (id,))
            original_request = cursor.fetchone()
            
            if not original_request:
                flash('Original request not found.', 'danger')
                return redirect(url_for('request_area'))
            
            original_quantity = int(original_request['quantity'])
            
            # If it's a return, handle partial returns
            if request_type == 'return':
                # Create a new return request
                signature_path = save_signature_file(signature_data)
                
                # Get user_name from original request
                user_name = original_request.get('user_name', '')
                
                cursor.execute("""
                    INSERT INTO requests 
                    (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, quantity, 
                     request_type, date_of_request, expected_return_date, notes, status, signature, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """, (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, return_quantity,
                      request_type, date_of_request, expected_return_date, notes, 'Returned', signature_path))
                
                # Calculate remaining quantity
                remaining_quantity = original_quantity - return_quantity
                
                if remaining_quantity > 0:
                    # Update original request with remaining quantity
                    cursor.execute("""
                        UPDATE requests 
                        SET quantity = %s
                        WHERE id = %s
                    """, (remaining_quantity, id))
                else:
                    # Full return - mark original as Returned instead of deleting
                    cursor.execute("""
                        UPDATE requests 
                        SET status = 'Returned', quantity = 0
                        WHERE id = %s
                    """, (id,))
                
                # Add returned quantity back to inventory
                cursor.execute("""
                    UPDATE inventory 
                    SET quantity = quantity + %s
                    WHERE item_name = %s 
                    AND item_type = %s 
                    AND location = %s
                """, (return_quantity, item_name, item_type, originating_dept))
                
                connection.commit()
                
                if remaining_quantity > 0:
                    flash(f'Partial return successful! {return_quantity} returned, {remaining_quantity} remaining. Inventory updated.', 'success')
                else:
                    flash('Full return successful! Inventory updated.', 'success')
            else:
                # Regular update for non-return types
                cursor.execute("""
                    UPDATE requests 
                    SET user_id = %s, originating_dept = %s, receiving_dept = %s, 
                        item_name = %s, item_type = %s, quantity = %s, 
                        request_type = %s, date_of_request = %s, expected_return_date = %s, notes = %s
                    WHERE id = %s
                """, (user_id, originating_dept, receiving_dept, item_name, item_type, return_quantity,
                      request_type, date_of_request, expected_return_date, notes, id))
                
                connection.commit()
                flash('Request updated successfully!', 'success')
                
        except Exception as e:
            connection.rollback()
            flash(f'Error updating request: {str(e)}', 'danger')
            print(f"Edit request error: {e}")
        finally:
            cursor.close()
            connection.close()
        
        return redirect(url_for('return_list'))
    
    # GET request - fetch the request to edit
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM requests WHERE id = %s", (id,))
        request_data = cursor.fetchone()
        cursor.close()
    except Exception as e:
        flash(f'Error fetching request: {str(e)}', 'danger')
        request_data = None
    finally:
        connection.close()
    
    if not request_data:
        flash('Request not found.', 'danger')
        return redirect(url_for('request_area'))
    
    return render_template('edit_request.html', request=request_data)

@app.route('/return_request/<int:id>', methods=['POST'])
@login_required
def return_request(id):
    """Handle return submission from the modal"""
    connection = get_db_connection()
    if not connection:
        flash('Database connection failed.', 'danger')
        return redirect(url_for('request_area'))
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Get the original request
        cursor.execute("SELECT * FROM requests WHERE id = %s", (id,))
        original_request = cursor.fetchone()
        
        if not original_request:
            flash('Request not found.', 'danger')
            return redirect(url_for('request_area'))
        
        # Get form data from modal
        return_quantity = int(request.form.get('return_quantity', 0))
        return_notes = request.form.get('return_notes', '')
        
        if return_quantity <= 0:
            flash('Invalid return quantity.', 'danger')
            return redirect(url_for('request_area'))
        
        original_quantity = int(original_request['quantity'])
        
        # Get request details
        user_id = original_request['user_id']
        user_name = original_request.get('user_name', '')
        originating_dept = original_request['originating_dept']
        receiving_dept = original_request['receiving_dept']
        item_name = original_request['item_name']
        item_type = original_request['item_type']
        date_of_request = original_request['date_of_request']
        expected_return_date = original_request['expected_return_date']
        
        # Create a new return request record
        cursor.execute("""
            INSERT INTO requests 
            (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, quantity, 
             request_type, date_of_request, expected_return_date, notes, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
        """, (user_id, user_name, originating_dept, receiving_dept, item_name, item_type, return_quantity,
              'return', date_of_request, expected_return_date, return_notes, 'Returned'))
        
        # Calculate remaining quantity
        remaining_quantity = original_quantity - return_quantity
        
        if remaining_quantity > 0:
            # Update original request with remaining quantity
            cursor.execute("""
                UPDATE requests 
                SET quantity = %s
                WHERE id = %s
            """, (remaining_quantity, id))
        else:
            # Full return - mark original as Returned
            cursor.execute("""
                UPDATE requests 
                SET status = 'Returned'
                WHERE id = %s
            """, (id,))
        
        # Add returned quantity back to inventory
        cursor.execute("""
            UPDATE inventory 
            SET quantity = quantity + %s
            WHERE item_name = %s 
            AND item_type = %s 
            AND location = %s
        """, (return_quantity, item_name, item_type, originating_dept))
        
        connection.commit()
        
        if remaining_quantity > 0:
            flash(f'Partial return successful! {return_quantity} returned, {remaining_quantity} remaining. Inventory updated.', 'success')
        else:
            flash('Full return successful! Inventory updated.', 'success')
            
    except Exception as e:
        connection.rollback()
        flash(f'Error processing return: {str(e)}', 'danger')
        print(f"Return request error: {e}")
    finally:
        cursor.close()
        connection.close()
    
    return redirect(url_for('request_area'))

@app.route('/test_automated_reminders')
@login_required
def test_automated_reminders():
    """Manual trigger for testing automated reminders"""
    if session.get('role') != 'admin':
        flash('Admin access required.', 'danger')
        return redirect(url_for('dashboard'))
    
    # Run the automated reminder check
    check_and_send_automated_reminders()
    
    flash('Automated reminder check completed! Check console logs for details.', 'success')
    return redirect(url_for('notifications'))

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)
