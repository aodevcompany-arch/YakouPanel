package certbot

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestYakouProductionPromotion(t *testing.T) {
	for _, staging := range []bool{false, true} {
		t.Run(map[bool]string{false: "promote", true: "keep-test"}[staging], func(t *testing.T) {
			root := t.TempDir()
			domain := "example.com"
			dir := filepath.Join(root, "live", domain)
			if err := os.MkdirAll(dir, 0700); err != nil {
				t.Fatal(err)
			}
			if err := os.MkdirAll(filepath.Join(root, "renewal"), 0700); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(root, "renewal", domain+".conf"), []byte("test"), 0600); err != nil {
				t.Fatal(err)
			}
			key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
			if err != nil {
				t.Fatal(err)
			}
			c := x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "(STAGING) Pretend CA"}, DNSNames: []string{domain}, NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Hour)}
			der, err := x509.CreateCertificate(rand.Reader, &c, &c, &key.PublicKey, key)
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, "fullchain.pem"), pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), 0600); err != nil {
				t.Fatal(err)
			}
			if !lineageIsStaging(root, domain) {
				t.Fatal("missed staging issuer")
			}
			capture := filepath.Join(root, "args")
			bin := filepath.Join(root, "fake")
			script := "#!/bin/sh\nprintf '%s\\n' \"$@\" > '" + capture + "'\necho 'Keeping the existing certificate'\n"
			if err = os.WriteFile(bin, []byte(script), 0700); err != nil {
				t.Fatal(err)
			}
			r := &Runner{Binary: bin, LERoot: root}
			result, err := r.Issue(domain, "/var/www/test", "admin@example.com", staging, nil)
			b, e := os.ReadFile(capture)
			if e != nil {
				t.Fatal(e)
			}
			args := string(b)
			if staging {
				if err != nil || !result.Skipped || !strings.Contains(args, "--staging") || strings.Contains(args, "--force-renewal") {
					t.Fatalf("unexpected staging result: %v %s", err, args)
				}
			} else {
				if err == nil || result.Reason != "staging_retained" || !strings.Contains(args, "--force-renewal") || !strings.Contains(args, "https://acme-v02.api.letsencrypt.org/directory") || strings.Contains(args, "--keep-until-expiring") {
					t.Fatalf("promotion not enforced: %v %s", err, args)
				}
			}
		})
	}
}
