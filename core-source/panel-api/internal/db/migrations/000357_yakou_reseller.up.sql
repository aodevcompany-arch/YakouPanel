CREATE TABLE yakou_resellers (
 user_id CHAR(26) NOT NULL PRIMARY KEY,
 max_clients INT UNSIGNED NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT TRUE,
 FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE yakou_reseller_clients (
 client_id CHAR(26) NOT NULL PRIMARY KEY,
 reseller_id CHAR(26) NOT NULL,
 INDEX idx_yakou_reseller_clients (reseller_id),
 FOREIGN KEY (client_id) REFERENCES users(id) ON DELETE CASCADE,
 FOREIGN KEY (reseller_id) REFERENCES yakou_resellers(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE yakou_reseller_requests (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
 reseller_id CHAR(26) NOT NULL,
 email VARCHAR(255) NOT NULL,
 domain VARCHAR(253) NOT NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'pending',
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX idx_yakou_reseller_requests (reseller_id,status),
 FOREIGN KEY (reseller_id) REFERENCES yakou_resellers(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
