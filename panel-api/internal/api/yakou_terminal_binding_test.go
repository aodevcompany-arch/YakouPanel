package api

import "testing"

func TestYakouTerminalSessionBinding(t *testing.T) {
	a := yakouTerminalBoundToken("session-a", "nonce-a")
	if len(a) != 43 || a != yakouTerminalBoundToken("session-a", "nonce-a") {
		t.Fatal("bad digest")
	}
	if a == yakouTerminalBoundToken("session-b", "nonce-a") || a == yakouTerminalBoundToken("session-a", "nonce-b") {
		t.Fatal("binding failed")
	}
	if a == "nonce-a" {
		t.Fatal("raw token stored")
	}
}
func TestYakouTerminalIdentityPolicy(t *testing.T) {
	for _, tc := range []struct {
		want, got, ip1, ip2, aal string
		allow                    bool
	}{
		{"u", "u", "1", "1", "aal1", true}, {"u", "u", "1", "2", "aal1", false}, {"u", "u", "1", "2", "aal2", true}, {"u", "v", "1", "1", "aal2", false}, {"u", "u", "1", "2", "", false}, {"", "", "1", "1", "aal2", false}, {"u", "u", "", "2", "aal2", false},
	} {
		if yakouTerminalIdentityAllowed(tc.want, tc.got, tc.ip1, tc.ip2, tc.aal) != tc.allow {
			t.Errorf("unexpected policy: %+v", tc)
		}
	}
}
