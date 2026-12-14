-- DeskLogix database schema (MySQL / MariaDB)
-- Matches the live XAMPP database the app runs on. Safe to run on an existing
-- database: tables are only created if they don't exist yet.
--
-- Usage:  mysql -u root -p < schema.sql

CREATE DATABASE IF NOT EXISTS ticketing;
USE ticketing;

CREATE TABLE IF NOT EXISTS users (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role          ENUM('Employee', 'Technician', 'Admin') NOT NULL,
    name          VARCHAR(255) NOT NULL,
    position      VARCHAR(100),
    division      VARCHAR(100),
    department    VARCHAR(100),   -- Technicians: their IT support group (e.g. 'Hardware support')
    company       VARCHAR(100),
    is_active     TINYINT(1) DEFAULT 1,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE IF NOT EXISTS tickets (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    requester_id   INT NOT NULL,
    technician_id  INT NULL,
    ticket_type    ENUM('Issue', 'Request') NOT NULL,
    subject        VARCHAR(255) NOT NULL,
    description    TEXT NOT NULL,
    assigned_group ENUM('Software support', 'Hardware support', 'Infrastructure support', 'ERP support') NOT NULL,
    status         ENUM('Pending Assignment', 'In Progress', 'Closed', 'Cancel')
                   NOT NULL DEFAULT 'Pending Assignment',
    solution       TEXT,
    remarks        TEXT,
    report_date    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    assigned_date  TIMESTAMP NULL DEFAULT NULL,
    closed_date    TIMESTAMP NULL DEFAULT NULL,
    is_archived    TINYINT(1) NOT NULL DEFAULT 0,  -- 1 = archived: hidden from the admin history log, row is kept
    FOREIGN KEY (requester_id)  REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (technician_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- Existing database created before the is_archived column? Add it with:
--      ALTER TABLE tickets ADD COLUMN is_archived TINYINT(1) NOT NULL DEFAULT 0 AFTER closed_date;

-- First admin account: the app has no sign-up page, so create one admin by hand.
-- 1. Generate a password hash (run inside the project's .venv):
--      python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YourStrongP@ss1'))"
-- 2. Insert it:
--      INSERT INTO users (name, email, password_hash, role)
--      VALUES ('Admin', 'admin@example.com', '<paste hash here>', 'Admin');
