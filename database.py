import sqlite3
from datetime import datetime, timedelta, timezone
from flask import g

DB_FILE = "ghurbodesh.db"
BD_TZ = timezone(timedelta(hours=6))


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_FILE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS hotels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    slug TEXT UNIQUE,
    district TEXT NOT NULL,
    address TEXT DEFAULT '',
    star_rating INTEGER NOT NULL DEFAULT 4,
    avg_rating REAL NOT NULL DEFAULT 0,
    guest_rating REAL NOT NULL DEFAULT 0,
    review_count INTEGER NOT NULL DEFAULT 0,
    amenities TEXT NOT NULL DEFAULT '[]',
    distance_from_center_km REAL NOT NULL DEFAULT 0,
    check_in_time TEXT NOT NULL DEFAULT '14:00',
    check_out_time TEXT NOT NULL DEFAULT '12:00',
    approval_status TEXT NOT NULL DEFAULT 'approved'
        CHECK (approval_status IN ('pending','approved','rejected'))
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hotel_id INTEGER NOT NULL REFERENCES hotels(id) ON DELETE CASCADE,
    room_number TEXT,
    category TEXT NOT NULL,
    price_per_night INTEGER NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 2,
    floor INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available','occupied','cleaning','maintenance'))
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_ref TEXT UNIQUE,
    user_id INTEGER REFERENCES users(id),
    hotel_id INTEGER REFERENCES hotels(id),
    room_id INTEGER REFERENCES rooms(id),
    guest_name TEXT,
    phone TEXT,
    room_type TEXT,
    guests INTEGER NOT NULL DEFAULT 1,
    check_in TEXT NOT NULL,
    check_out TEXT NOT NULL,
    nights INTEGER NOT NULL DEFAULT 1,
    room_total INTEGER NOT NULL DEFAULT 0,
    souvenir_total INTEGER NOT NULL DEFAULT 0,
    souvenir_note TEXT,
    total_amount INTEGER NOT NULL DEFAULT 0,
    confirmation_code TEXT,
    source TEXT NOT NULL DEFAULT 'online' CHECK (source IN ('online','walk-in')),
    id_type TEXT,
    id_number TEXT,
    id_verified INTEGER NOT NULL DEFAULT 0,
    checked_in_at TEXT,
    checked_out_at TEXT,
    status TEXT NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('confirmed','checked_in','checked_out','cancelled')),
    payment_status TEXT NOT NULL DEFAULT 'unpaid'
        CHECK (payment_status IN ('unpaid','paid'))
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id TEXT NOT NULL UNIQUE,
    invoice_no TEXT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    method TEXT NOT NULL,
    payment_reference TEXT,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('success','failed')),
    failure_reason TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL UNIQUE REFERENCES bookings(id),
    hotel_id INTEGER NOT NULL REFERENCES hotels(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_update_hotel_rating
AFTER INSERT ON reviews
BEGIN
    UPDATE hotels
    SET avg_rating = (SELECT ROUND(AVG(rating), 1) FROM reviews WHERE hotel_id = NEW.hotel_id),
        review_count = (SELECT COUNT(*) FROM reviews WHERE hotel_id = NEW.hotel_id)
    WHERE id = NEW.hotel_id;
END;
"""


def init_db():
    """Create tables and insert demo data for all team features."""
    db = sqlite3.connect(DB_FILE)
    db.executescript(SCHEMA)

    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        today_dt = datetime.now(BD_TZ).date()
        today = today_dt.isoformat()
        plus_1 = (today_dt + timedelta(days=1)).isoformat()
        plus_2 = (today_dt + timedelta(days=2)).isoformat()
        plus_3 = (today_dt + timedelta(days=3)).isoformat()
        plus_5 = (today_dt + timedelta(days=5)).isoformat()
        plus_7 = (today_dt + timedelta(days=7)).isoformat()

        db.executescript("""
        INSERT INTO users (id, name, email) VALUES
            (1, 'Rahim Uddin',  'rahim@example.com'),
            (2, 'Karim Hossain','karim@example.com'),
            (3, 'Nusrat Jahan', 'nusrat@example.com'),
            (4, 'Tanvir Ahmed', 'tanvir@example.com');

        -- Hotels (IDs 1-2 for Payment/Reviews + IDs 3-7 for Front-Desk/Comparison)
        INSERT INTO hotels (id, name, slug, district, address, star_rating, guest_rating, review_count, amenities, distance_from_center_km, approval_status) VALUES
            (1, 'Sea Pearl Resort', 'sea-pearl-resort', 'Cox''s Bazar', 'Inani Beach, Cox''s Bazar', 5, 9.0, 0,
             '["Free Wi-Fi","Pool","Sea View","Breakfast Included","Parking"]', 18.0, 'approved'),
            (2, 'Srimangal Tea Resort', 'srimangal-tea-resort', 'Moulvibazar', 'Srimangal, Moulvibazar', 4, 8.5, 0,
             '["Free Wi-Fi","Garden","Breakfast Included","Parking"]', 3.5, 'approved'),
            (3, 'Inani Shore Resort', 'inani-shore-resort', 'Cox''s Bazar', 'Marine Drive, Inani, Ukhia', 5, 8.9, 1240,
             '["Free Wi-Fi","Pool","Sea View","Breakfast Included","Airport Shuttle","Spa","Parking"]', 24.0, 'approved'),
            (4, 'Kolatoli Bay Hotel', 'kolatoli-bay-hotel', 'Cox''s Bazar', 'Kolatoli Road, Cox''s Bazar Sadar', 4, 8.2, 860,
             '["Free Wi-Fi","Sea View","Breakfast Included","Parking","Restaurant"]', 2.5, 'approved'),
            (5, 'Laboni Point Inn', 'laboni-point-inn', 'Cox''s Bazar', 'Laboni Beach Point, Cox''s Bazar Sadar', 3, 7.6, 410,
             '["Free Wi-Fi","Parking","Restaurant"]', 0.8, 'approved'),
            (6, 'Srimangal Tea Valley Resort', 'srimangal-tea-valley-resort', 'Moulvibazar', 'Radhanagar, Srimangal', 4, 9.1, 530,
             '["Free Wi-Fi","Pool","Breakfast Included","Garden","Parking","Bicycle Rental"]', 4.0, 'approved'),
            (7, 'Nilgiri Cloud Retreat', 'nilgiri-cloud-retreat', 'Bandarban', 'Thanchi Road, Bandarban', 3, 0.0, 0,
             '["Mountain View","Restaurant"]', 46.0, 'pending');

        -- Rooms (IDs 1-3 for Payment/Reviews + IDs 4-21 for Front-Desk/Comparison)
        INSERT INTO rooms (id, hotel_id, room_number, category, price_per_night, capacity, floor, status) VALUES
            (1, 1, '301', 'Deluxe Double', 8000, 2, 3, 'available'),
            (2, 1, '302', 'Standard Single', 4500, 1, 3, 'available'),
            (3, 2, 'G01', 'Garden Cottage', 6000, 3, 1, 'available'),
            (4, 3, '101', 'Deluxe', 9500, 2, 1, 'available'),
            (5, 3, '102', 'Deluxe', 9500, 2, 1, 'available'),
            (6, 3, '103', 'Deluxe', 9500, 2, 1, 'maintenance'),
            (7, 3, '201', 'Suite', 16000, 4, 2, 'available'),
            (8, 3, '202', 'Suite', 16000, 4, 2, 'available'),
            (9, 4, '101', 'Standard', 4500, 2, 1, 'available'),
            (10, 4, '102', 'Standard', 4500, 2, 1, 'available'),
            (11, 4, '201', 'Deluxe', 6500, 3, 2, 'available'),
            (12, 4, '202', 'Deluxe', 6500, 3, 2, 'available'),
            (13, 5, '11', 'Standard', 2800, 2, 1, 'available'),
            (14, 5, '12', 'Standard', 2800, 2, 1, 'available'),
            (15, 5, '21', 'Family', 4200, 4, 2, 'available'),
            (16, 6, 'C1', 'Cottage', 7000, 3, 1, 'available'),
            (17, 6, 'C2', 'Cottage', 7000, 3, 1, 'available'),
            (18, 6, 'C3', 'Cottage', 7000, 3, 1, 'available'),
            (19, 7, '1', 'Standard', 3500, 2, 1, 'available');

        -- Bookings 1-7 (Payment & Reviews demo data)
        INSERT INTO bookings (id, booking_ref, user_id, hotel_id, room_id, guest_name, phone, room_type, guests,
                              check_in, check_out, nights, room_total, souvenir_total, souvenir_note,
                              total_amount, confirmation_code, status, payment_status) VALUES
            (1, 'GD-PAY001', 1, 1, 1, 'Rahim Uddin', '01711000001', 'Deluxe Double', 2, '2026-12-12', '2026-12-15', 3, 24000, 1200, 'Souvenirs (2 Pack)', 25200, '482913', 'confirmed',   'unpaid'),
            (2, 'GD-PAY002', 1, 1, 1, 'Rahim Uddin', '01711000001', 'Deluxe Double', 2, '2026-12-20', '2026-12-22', 2, 16000,    0, NULL,                  16000, '739104', 'confirmed',   'unpaid'),
            (3, 'GD-REV003', 1, 1, 1, 'Rahim Uddin', '01711000001', 'Deluxe Double', 2, '2026-10-12', '2026-10-15', 3, 24000,    0, NULL,                  24000, '115577', 'checked_out', 'paid'),
            (4, 'GD-REV004', 1, 1, 2, 'Rahim Uddin', '01711000001', 'Standard Single', 1, '2027-01-05', '2027-01-07', 2, 9000,   0, NULL,                   9000, '660214', 'confirmed',   'paid'),
            (5, 'GD-REV005', 2, 1, 1, 'Karim Hossain', '01711000002', 'Deluxe Double', 2, '2026-10-01', '2026-10-04', 3, 24000,  0, NULL,                  24000, '300111', 'checked_out', 'paid'),
            (6, 'GD-REV006', 3, 1, 1, 'Nusrat Jahan', '01711000003', 'Deluxe Double', 2, '2026-10-05', '2026-10-08', 3, 24000,   0, NULL,                  24000, '300222', 'checked_out', 'paid'),
            (7, 'GD-REV007', 4, 1, 1, 'Tanvir Ahmed', '01711000004', 'Deluxe Double', 2, '2026-10-09', '2026-10-11', 2, 16000,   0, NULL,                  16000, '300333', 'checked_out', 'paid');

        INSERT INTO reviews (booking_id, hotel_id, user_id, rating, comment, created_at) VALUES
            (5, 1, 2, 5, 'Very neat and clean and staff behaviour is good.', '2026-10-25 10:00:00'),
            (6, 1, 3, 4, 'Lovely sea view and tasty breakfast.',              '2026-10-24 18:30:00'),
            (7, 1, 4, 5, 'Great location, will visit again.',                 '2026-10-23 09:15:00');
        """)

        # Seed Sadman's 4 Front-Desk bookings dynamically anchored to "today"
        db.executemany(
            """INSERT INTO bookings (booking_ref, hotel_id, guest_name, phone, room_type, guests,
                                     check_in, check_out, nights, total_amount, confirmation_code, status, payment_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', 'unpaid')""",
            [
                ("GD-7Q2K9A", 3, "Nusrat Jahan",   "01712345678", "Deluxe",   2, today,  plus_2, 2, 19000, "7Q2K9A"),
                ("GD-M4XP2R", 3, "Tanvir Ahmed",   "01898765432", "Suite",    3, today,  plus_3, 3, 48000, "M4XP2R"),
                ("GD-H8TC5W", 3, "Farhana Rahman", "01555123456", "Deluxe",   1, plus_5, plus_7, 2, 19000, "H8TC5W"),
                ("GD-K3NV7D", 4, "Rafiq Islam",    "01911222333", "Standard", 2, today,  plus_1, 1,  4500, "K3NV7D"),
            ],
        )
        db.commit()
    db.close()