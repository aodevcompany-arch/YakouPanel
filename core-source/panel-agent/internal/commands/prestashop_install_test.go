package commands

import "testing"

func TestIsPrestaShopPHPVersionSupported(t *testing.T) {
	for version, want := range map[string]bool{
		"8.1": true,
		"7.4": false,
		"8.0": false,
		"8.2": false,
		"8.3": false,
		"8.4": false,
		"8.5": false,
		"":    false,
	} {
		if got := isPrestaShopPHPVersionSupported(version); got != want {
			t.Errorf("isPrestaShopPHPVersionSupported(%q) = %v, want %v", version, got, want)
		}
	}
}
