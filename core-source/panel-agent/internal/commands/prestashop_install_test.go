package commands

import (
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
