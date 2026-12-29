DROP TABLE yakou_reseller_actions;
ALTER TABLE yakou_reseller_requests DROP COLUMN package_id;
ALTER TABLE yakou_resellers DROP COLUMN packages_restricted;
DROP TABLE yakou_reseller_packages;
