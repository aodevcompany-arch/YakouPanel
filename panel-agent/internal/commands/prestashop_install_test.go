package commands

import (
	"archive/zip"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestIsPrestaShopPHPVersionSupported(t *testing.T) {
	for version, want := range map[string]bool{
		"8.1": true,
		"8.2": true,
		"8.3": true,
		"8.4": true,
		"8.5": true,
		"7.4": false,
		"8.0": false,
		"8.6": false,
		"9.0": false,
		"8.1.0": false,
		"": false,
	} {
		if got := isPrestaShopPHPVersionSupported(version); got != want {
			t.Errorf("isPrestaShopPHPVersionSupported(%q) = %v, want %v", version, got, want)
		}
	}
}

func validPrestaShopPHPInfo() prestashopPHPInfo {
	return prestashopPHPInfo{
		Version: "8.5",
		Extensions: []string{
			"Core", "curl", "dom", "fileinfo", "gd", "iconv", "intl",
			"json", "mbstring", "openssl", "PDO", "pdo_mysql", "SimpleXML", "zip",
		},
		AllowURLFopen: true,
		MemoryLimitBytes: prestashopMinimumPHPMemory,
	}
}

func TestValidatePrestaShopPHPInfo_AcceptsSupportedRuntime(t *testing.T) {
	if err := validatePrestaShopPHPInfo(validPrestaShopPHPInfo()); err != nil {
		t.Fatalf("valid PHP runtime rejected: %v", err)
	}
}

func TestValidatePrestaShopPHPInfo_RejectsUnsupportedPHP(t *testing.T) {
	info := validPrestaShopPHPInfo()
	info.Version = "8.6"
	err := validatePrestaShopPHPInfo(info)
	if err == nil || !strings.Contains(err.Error(), "requires PHP 8.1") {
		t.Fatalf("unsupported PHP version error = %v", err)
	}
}

func TestValidatePrestaShopPHPInfo_RejectsMissingExtensions(t *testing.T) {
	info := validPrestaShopPHPInfo()
	info.Extensions = []string{"curl", "json", "pdo"}
	err := validatePrestaShopPHPInfo(info)
	if err == nil || !strings.Contains(err.Error(), "pdo_mysql") {
		t.Fatalf("missing extension error = %v", err)
	}
}

func TestValidatePrestaShopPHPInfo_RejectsDisabledURLFopen(t *testing.T) {
	info := validPrestaShopPHPInfo()
	info.AllowURLFopen = false
	err := validatePrestaShopPHPInfo(info)
	if err == nil || !strings.Contains(err.Error(), "allow_url_fopen=On") {
		t.Fatalf("allow_url_fopen error = %v", err)
	}
}

func TestValidatePrestaShopPHPInfo_RejectsLowMemoryLimit(t *testing.T) {
	info := validPrestaShopPHPInfo()
	info.MemoryLimitBytes = 256 * 1024 * 1024
	err := validatePrestaShopPHPInfo(info)
	if err == nil || !strings.Contains(err.Error(), "at least 512M") {
		t.Fatalf("memory limit error = %v", err)
	}
}

func TestValidatePrestaShopPHPInfo_AcceptsUnlimitedMemory(t *testing.T) {
	info := validPrestaShopPHPInfo()
	info.MemoryLimitBytes = -1
	if err := validatePrestaShopPHPInfo(info); err != nil {
		t.Fatalf("unlimited memory limit rejected: %v", err)
	}
}

func TestValidatePrestaShopPHPInfoForVersionRequiresExactDomainRuntime(t *testing.T) {
	info := validPrestaShopPHPInfo()
	if err := validatePrestaShopPHPInfoForVersion(info, "8.5"); err != nil {
		t.Fatalf("matching domain PHP version rejected: %v", err)
	}
	if err := validatePrestaShopPHPInfoForVersion(info, "8.4"); err == nil || !strings.Contains(err.Error(), "assigned PHP 8.4") {
		t.Fatalf("mismatched domain PHP version error = %v", err)
	}
}


type prestashopTestZipEntry struct {
	name string
	mode os.FileMode
	body string
}

func writePrestaShopTestZIP(t *testing.T, entries []prestashopTestZipEntry) string {
	t.Helper()
	file := filepath.Join(t.TempDir(), "test.zip")
	out, err := os.Create(file)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(out)
	for _, entry := range entries {
		header := &zip.FileHeader{Name: entry.name}
		if entry.mode != 0 {
			header.SetMode(entry.mode)
		}
		w, err := zw.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write([]byte(entry.body)); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
	return file
}

func TestValidatePrestaShopZipArchive_AcceptsRequiredFilesAndDirectories(t *testing.T) {
	archive := writePrestaShopTestZIP(t, []prestashopTestZipEntry{
		{name: "prestashop.zip", body: "inner archive marker"},
		{name: "install/index_cli.php", body: "<?php"},
		{name: "app/config/services.yml", body: "services: {}"},
		{name: "modules/example/module.php", body: "<?php"},
	})
	if err := validatePrestaShopZipArchive(archive, []string{"prestashop.zip"}); err != nil {
		t.Fatalf("valid outer archive rejected: %v", err)
	}
	if err := validatePrestaShopZipArchive(archive, []string{"install/index_cli.php", "app", "modules"}); err != nil {
		t.Fatalf("valid inner archive rejected: %v", err)
	}
}

func TestValidatePrestaShopZipArchive_RejectsTraversal(t *testing.T) {
	archive := writePrestaShopTestZIP(t, []prestashopTestZipEntry{
		{name: "install/index_cli.php", body: "<?php"},
		{name: "../outside.php", body: "<?php"},
	})
	if err := validatePrestaShopZipArchive(archive, []string{"install/index_cli.php"}); err == nil || !strings.Contains(err.Error(), "escapes") {
		t.Fatalf("traversal archive error = %v", err)
	}
}

func TestValidatePrestaShopZipArchive_RejectsSymlinks(t *testing.T) {
	archive := writePrestaShopTestZIP(t, []prestashopTestZipEntry{
		{name: "install/index_cli.php", body: "<?php"},
		{name: "install/link", mode: os.ModeSymlink | 0o777, body: "/etc/passwd"},
	})
	if err := validatePrestaShopZipArchive(archive, []string{"install/index_cli.php"}); err == nil || !strings.Contains(err.Error(), "symlink") {
		t.Fatalf("symlink archive error = %v", err)
	}
}

func TestValidatePrestaShopZipArchive_RejectsDuplicatePaths(t *testing.T) {
	archive := writePrestaShopTestZIP(t, []prestashopTestZipEntry{
		{name: "install/index_cli.php", body: "first"},
		{name: "install/index_cli.php", body: "second"},
	})
	if err := validatePrestaShopZipArchive(archive, []string{"install/index_cli.php"}); err == nil || !strings.Contains(err.Error(), "duplicate") {
		t.Fatalf("duplicate archive error = %v", err)
	}
}

func TestParsePrestaShopSiteURL(t *testing.T) {
	domain, baseURI, err := parsePrestaShopSiteURL("https://Shop.Example.com/shop")
	if err != nil {
		t.Fatalf("valid URL rejected: %v", err)
	}
	if domain != "shop.example.com" || baseURI != "/shop/" {
		t.Fatalf("parsed URL = (%q, %q), want (shop.example.com, /shop/)", domain, baseURI)
	}

	for _, invalid := range []string{
		"", "ftp://shop.example.com", "https:///shop",
		"https://user:secret@shop.example.com", "https://shop.example.com:8443",
		"https://shop.example.com/?redirect=evil", "https://shop.example.com/#fragment",
		"https://shop.example.com/../admin", "https://shop..example.com",
	} {
		if _, _, err := parsePrestaShopSiteURL(invalid); err == nil {
			t.Errorf("invalid site URL %q accepted", invalid)
		}
	}
}

func TestVerifyPrestaShopInstallResult(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "app", "config"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "index.php"), []byte("<?php"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "app", "config", "parameters.php"), []byte("<?php return [];"), 0o640); err != nil {
		t.Fatal(err)
	}
	if err := verifyPrestaShopInstallResult(root); err != nil {
		t.Fatalf("valid install result rejected: %v", err)
	}
	if err := os.Remove(filepath.Join(root, "index.php")); err != nil {
		t.Fatal(err)
	}
	if err := verifyPrestaShopInstallResult(root); err == nil {
		t.Fatal("missing storefront index.php should fail verification")
	}
}


func TestValidatePrestaShopFPMModules(t *testing.T) {
	required := map[string]bool{
		"curl": true, "dom": true, "fileinfo": true, "gd": true,
		"iconv": true, "intl": true, "json": true, "mbstring": true,
		"openssl": true, "pdo": true, "pdo_mysql": true, "simplexml": true, "zip": true,
	}
	if err := validatePrestaShopFPMModules(required, "8.5"); err != nil {
		t.Fatalf("complete PHP-FPM module set rejected: %v", err)
	}

	delete(required, "pdo_mysql")
	err := validatePrestaShopFPMModules(required, "8.5")
	if err == nil || !strings.Contains(err.Error(), "pdo_mysql") {
		t.Fatalf("missing FPM pdo_mysql error = %v", err)
	}
}

func TestPrestaShopPoolMemoryLimit(t *testing.T) {
	config := `[yakoupanel-alice]
php_value[memory_limit] = 512M
php_admin_value[memory_limit] = 768M
`
	got, ok := prestashopPoolMemoryLimit(config)
	if !ok || got != "768M" {
		t.Fatalf("pool memory_limit = (%q, %v), want (768M, true)", got, ok)
	}

	config = `[yakoupanel-alice]
php_value[memory_limit] = 512M
`
	got, ok = prestashopPoolMemoryLimit(config)
	if !ok || got != "512M" {
		t.Fatalf("pool php_value memory_limit = (%q, %v), want (512M, true)", got, ok)
	}

	if _, ok := prestashopPoolMemoryLimit("[yakoupanel-alice]\nuser = alice\n"); ok {
		t.Fatal("pool memory_limit should be absent when no directive is present")
	}
}

func TestParsePrestaShopMemoryLimit(t *testing.T) {
	for value, want := range map[string]int64{
		"512M": 512 * 1024 * 1024,
		"1G":   1024 * 1024 * 1024,
		"256K": 256 * 1024,
		"4096": 4096,
		"-1":   -1,
		" 512m ": 512 * 1024 * 1024,
	} {
		got, err := parsePrestaShopMemoryLimit(value)
		if err != nil || got != want {
			t.Errorf("parsePrestaShopMemoryLimit(%q) = (%d, %v), want (%d, nil)", value, got, err, want)
		}
	}
	for _, value := range []string{"", "-2M", "512MB", "999999999999999999999G", "abc"} {
		if _, err := parsePrestaShopMemoryLimit(value); err == nil {
			t.Errorf("parsePrestaShopMemoryLimit(%q) unexpectedly succeeded", value)
		}
	}
}

func TestValidatePrestaShopMemoryLimit(t *testing.T) {
	if err := validatePrestaShopMemoryLimit("512M", "PHP-FPM 8.5"); err != nil {
		t.Fatalf("minimum supported FPM memory limit rejected: %v", err)
	}
	if err := validatePrestaShopMemoryLimit("-1", "PHP-FPM 8.5"); err != nil {
		t.Fatalf("unlimited FPM memory limit rejected: %v", err)
	}
	if err := validatePrestaShopMemoryLimit("256M", "PHP-FPM 8.5"); err == nil || !strings.Contains(err.Error(), "at least 512M") {
		t.Fatalf("low FPM memory limit error = %v", err)
	}
	if err := validatePrestaShopMemoryLimit("0M", "PHP-FPM 8.5"); err == nil {
		t.Fatal("zero FPM memory limit must be rejected")
	}
}
