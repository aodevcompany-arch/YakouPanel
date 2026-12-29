package commands

import "testing"

// JAB-379: buildApparmorProfileList is the single source of the yakoupanel-profile
// filtering shared by security.apparmor.status (with denial scrape) and the
// lightweight security.apparmor.summary (dashboard degraded-alert source). Pin
// the hard-won special cases: non-yakoupanel skip, `//` child-shadow skip,
// yakoupanel-ssh-shell unconfined-by-design skip, and missing-profile reporting.
func TestBuildApparmorProfileList(t *testing.T) {
	raw := map[string]string{
		"yakoupanel-bulwark":                     "enforce",
		"yakoupanel-panel":                       "complain",
		"stalwart-mail":                      "enforce",
		"yakoupanel-panel//null-/usr/sbin/other": "complain", // child shadow — skip
		"yakoupanel-ssh-shell":                   "unconfined", // by-design — skip
		"mariadbd":                           "enforce",    // non-yakoupanel — skip
		"yakoupanel-fpm-app":                     "enforce",
	}

	profiles, _ := buildApparmorProfileList(raw)

	got := map[string]string{}
	for _, p := range profiles {
		got[p.Name] = p.Mode
	}

	// Kept, with their real modes.
	for name, wantMode := range map[string]string{
		"yakoupanel-bulwark": "enforce",
		"yakoupanel-panel":   "complain",
		"stalwart-mail":  "enforce",
		"yakoupanel-fpm-app": "enforce",
	} {
		if got[name] != wantMode {
			t.Errorf("profile %q: want mode %q, got %q", name, wantMode, got[name])
		}
	}

	// Skipped entirely.
	for _, name := range []string{
		"yakoupanel-panel//null-/usr/sbin/other",
		"yakoupanel-ssh-shell",
		"mariadbd",
	} {
		if _, ok := got[name]; ok {
			t.Errorf("profile %q must be filtered out, but appeared as %q", name, got[name])
		}
	}
}

// An allowlisted profile absent from aa-status is reported (GH #679) — as
// "missing" (genuine failure) or "kernel-gated" (deliberate skip on kernels
// without unix mediation). Which one is host-dependent (reads /sys), so assert
// the row exists with one of those two modes rather than pinning the kernel.
func TestBuildApparmorProfileList_AbsentProfileReported(t *testing.T) {
	// yakoupanel-bulwark present; the other allowlisted profiles are absent.
	profiles, _ := buildApparmorProfileList(map[string]string{
		"yakoupanel-bulwark": "enforce",
	})

	got := map[string]string{}
	for _, p := range profiles {
		got[p.Name] = p.Mode
	}

	for _, name := range []string{"yakoupanel-panel", "stalwart-mail", "yakoupanel-fpm-app"} {
		mode, ok := got[name]
		if !ok {
			t.Errorf("absent allowlisted profile %q must be reported, not omitted", name)
			continue
		}
		if mode != "missing" && mode != "kernel-gated" {
			t.Errorf("absent profile %q: want missing|kernel-gated, got %q", name, mode)
		}
	}
}
