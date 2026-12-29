package services

import (
	"testing"
	"time"
)

func TestPanelCertRetryDelay(t *testing.T) {
	now := time.Date(2026, 12, 7, 14, 54, 0, 0, time.UTC)
	tests := []struct {
		msg  string
		want time.Duration
	}{
		{"internal: certbot issue failed", 3 * time.Hour},
		{"rate_limited: retry after 2026-12-07 23:07:06 UTC", 8*time.Hour + 18*time.Minute + 6*time.Second},
		{"too many certificates (5) already issued, retry after 2026-12-07 20:22:39 UTC", 5*time.Hour + 33*time.Minute + 39*time.Second},
		{"rate_limited: retry after 2026-12-07 15:00:00 UTC", 3 * time.Hour},
		{"rate_limited", 24 * time.Hour},
		{"rate_limited: retry after 2026-99-07 23:00:00 UTC", 24 * time.Hour},
	}
	for _, tt := range tests {
		if got := PanelCertRetryDelay(tt.msg, now); got != tt.want {
			t.Errorf("%s: got %v, want %v", tt.msg, got, tt.want)
		}
	}
}
