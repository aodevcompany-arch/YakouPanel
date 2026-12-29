package certbot

import "strings"

// Detect actual test CA rather than relying on a stale settings flag.
func lineageIsStaging(root, domain string) bool {
	cert, err := ReadLineageCert(root, domain)
	if err != nil {
		return false
	}
	return strings.Contains(strings.ToUpper(cert.Issuer.String()), "STAGING")
}
