CREATE TABLE yakou_reseller_packages (
 reseller_id CHAR(26) NOT NULL,
 package_id CHAR(26) NOT NULL,
 PRIMARY KEY (reseller_id, package_id),
 FOREIGN KEY (reseller_id) REFERENCES yakou_resellers(user_id) ON DELETE CASCADE,
 FOREIGN KEY (package_id) REFERENCES hosting_packages(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
ALTER TABLE yakou_resellers ADD COLUMN packages_restricted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE yakou_reseller_requests ADD COLUMN package_id CHAR(26) NULL;
CREATE TABLE yakou_reseller_actions (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
 reseller_id CHAR(26) NOT NULL,
 client_id CHAR(26) NOT NULL,
 action VARCHAR(20) NOT NULL,
 package_id CHAR(26) NULL,
 status VARCHAR(16) NOT NULL DEFAULT 'pending',
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 resolved_at DATETIME(6) NULL,
 INDEX idx_yakou_actions (reseller_id,status),
 FOREIGN KEY (reseller_id) REFERENCES yakou_resellers(user_id) ON DELETE CASCADE,
 FOREIGN KEY (client_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
