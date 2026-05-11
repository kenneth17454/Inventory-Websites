-- Actutek Philippines Corporation - Inventory System Database
-- Dashboard, Settings, and Inventory only

-- Create database if not exists
CREATE DATABASE IF NOT EXISTS inventory;
USE inventory;

-- Users table for authentication and profile
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    full_name VARCHAR(100),
    department VARCHAR(100),
    position VARCHAR(100),
    email VARCHAR(100),
    role VARCHAR(20) DEFAULT 'user',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Inventory table
CREATE TABLE IF NOT EXISTS inventory (
    id INT AUTO_INCREMENT PRIMARY KEY,
    item_name VARCHAR(200) NOT NULL,
    item_type VARCHAR(100),
    quantity INT DEFAULT 1,
    location VARCHAR(100),
    serial_number VARCHAR(100),
    asset_number VARCHAR(100),
    status ENUM('void', 'assigned') DEFAULT 'void',
    allocation VARCHAR(200),
    remarks TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Notifications table for user alerts
CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(50) NOT NULL,
    request_id INT,
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    type ENUM('success', 'error', 'info', 'warning') DEFAULT 'info',
    is_read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_user_id (user_id),
    INDEX idx_is_read (is_read)
);

-- Requests table for borrow/return requests
CREATE TABLE IF NOT EXISTS requests (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(50) NOT NULL,
    user_name VARCHAR(255),
    originating_dept VARCHAR(100) NOT NULL,
    receiving_dept VARCHAR(100) NOT NULL,
    item_name VARCHAR(200) NOT NULL,
    item_type VARCHAR(100) NOT NULL,
    quantity INT NOT NULL,
    request_type ENUM('borrowed', 'return') DEFAULT 'borrowed',
    date_of_request DATE,
    expected_return_date DATE,
    date_of_return DATE,
    notes TEXT,
    status ENUM('Pending', 'Approved', 'Returned') DEFAULT 'Pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Reminder logs table for tracking automated reminders
CREATE TABLE IF NOT EXISTS reminder_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    request_id INT NOT NULL,
    user_id VARCHAR(50),
    item_name VARCHAR(200),
    email_address VARCHAR(255),
    reminder_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    days_overdue INT,
    status ENUM('sent', 'failed') DEFAULT 'sent',
    error_message TEXT,
    FOREIGN KEY (request_id) REFERENCES requests(id) ON DELETE CASCADE
);

-- Activity logs table for tracking changes
CREATE TABLE IF NOT EXISTS activity_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(50),
    item_name VARCHAR(200),
    item_type VARCHAR(100),
    action ENUM('created', 'updated', 'borrowed', 'returned') DEFAULT 'created',
    quantity INT,
    location VARCHAR(100),
    details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Add user_name column to existing requests table (for databases that already exist)
ALTER TABLE requests ADD COLUMN user_name VARCHAR(255) AFTER user_id;

-- Add email_address column for sending reminders
ALTER TABLE requests ADD COLUMN email_address VARCHAR(255) AFTER user_name;

-- Add reminder tracking columns
ALTER TABLE requests ADD COLUMN reminder_sent INT DEFAULT 0;
ALTER TABLE requests ADD COLUMN last_reminder_date DATE;

-- Insert default admin user (password: admin123)
INSERT INTO users (username, password, email, role) VALUES 
('admin', 'admin123', 'admin@actutek.com', 'admin')
ON DUPLICATE KEY UPDATE username=username;
