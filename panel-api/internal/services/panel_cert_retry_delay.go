package services

import (
	"regexp"
	"strings"
	"time"
)

var panelACMEDeadline = regexp.MustCompile(`(?i)retry after ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) UTC`)

// PanelCertRetryDelay respects the explicit CA deadline, with a five-minute
// margin and at least the established three-hour retry interval.
func PanelCertRetryDelay(message string, now time.Time) time.Duration {
	delay := 3 * time.Hour
	lower := strings.ToLower(message)
	if !strings.Contains(lower, "rate_limited") && !strings.Contains(lower, "ratelimited") && !strings.Contains(lower, "too many certificates") {
		return delay
	}
	// With no parseable timestamp use a conservative 24-hour cooldown.
	matches := panelACMEDeadline.FindAllStringSubmatch(message, -1)
	found := false
	for _, m := range matches {
		when, err := time.Parse("2006-01-02 15:04:05", m[1])
		if err != nil {
			continue
		}
		found = true
		if d := when.Add(5 * time.Minute).Sub(now); d > delay {
			delay = d
		}
	}
	if !found {
		return 24 * time.Hour
	}
	return delay
}
