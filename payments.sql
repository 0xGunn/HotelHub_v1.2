CREATE TABLE IF NOT EXISTS booking_payments (
    booking_id INT UNSIGNED PRIMARY KEY,
    amount BIGINT UNSIGNED NOT NULL CHECK (amount > 0),
    method ENUM('cash', 'transfer', 'card') NOT NULL,
    paid_on DATE NOT NULL,
    FOREIGN KEY (booking_id) REFERENCES bookings(id),
    INDEX payment_date (paid_on)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
