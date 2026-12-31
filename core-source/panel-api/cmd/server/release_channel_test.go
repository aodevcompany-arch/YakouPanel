package main

import (
	"errors"
	"strings"
	"testing"
)

// A stable host whose settings read fails during the nightly update must stay
// on its current build. It used to fall back to "development" and reset to
// unreviewed main.
func TestUpdateBaseRef_UnreadableChannelStaysOnCurrentBuild(t *testing.T) {
	for _, channel := range []string{"", "stable", "development"} {
		ref, followStable := updateBaseRef(channel, errors.New("open database: connection refused"))
		if ref != "HEAD" || followStable {
			t.Errorf("updateBaseRef(%q, err) = (%q, %v), want (\"HEAD\", false)", channel, ref, followStable)
		}
	}
}

func TestUpdateBaseRef_Channels(t *testing.T) {
	if ref, follow := updateBaseRef("development", nil); ref != "origin/yakoupanel-core-source" || follow {
		t.Errorf("development = (%q, %v), want (\"origin/yakoupanel-core-source\", false)", ref, follow)
	}
	if _, follow := updateBaseRef("stable", nil); !follow {
		t.Error("stable must follow the `stable` tag")
	}
}

func TestParseReleaseChannel(t *testing.T) {
	for _, ok := range []string{"stable", "development"} {
		if got, err := parseReleaseChannel(ok); err != nil || got != ok {
			t.Errorf("parseReleaseChannel(%q) = (%q, %v)", ok, got, err)
		}
	}
	// An unknown value is not "development": treating it so would move a host
	// to main on a typo or a corrupt row.
	for _, bad := range []string{"", "Stable", "main", "dev"} {
		if got, err := parseReleaseChannel(bad); err == nil {
			t.Errorf("parseReleaseChannel(%q) = %q, want an error", bad, got)
		}
	}
}

func TestUpdateTargetRef_DefaultsToChannelPolicy(t *testing.T) {
	if ref, follow, err := updateTargetRef("development", nil, ""); err != nil || ref != "origin/yakoupanel-core-source" || follow {
		t.Fatalf("development default = (%q, %v, %v)", ref, follow, err)
	}
	if ref, follow, err := updateTargetRef("stable", nil, ""); err != nil || ref != "" || !follow {
		t.Fatalf("stable default = (%q, %v, %v)", ref, follow, err)
	}
}

func TestUpdateTargetRef_PinsOnlyDevelopmentCommits(t *testing.T) {
	const sha = "D85A2C556F7EF11EB3B8794F1760127DA418590B"
	if ref, follow, err := updateTargetRef("development", nil, sha); err != nil || ref != "d85a2c556f7ef11eb3b8794f1760127da418590b" || follow {
		t.Fatalf("development pin = (%q, %v, %v)", ref, follow, err)
	}
	if _, _, err := updateTargetRef("stable", nil, sha); err == nil {
		t.Fatal("stable channel accepted unsigned pinned source update")
	}
	if _, _, err := updateTargetRef("development", errors.New("database unavailable"), sha); err == nil {
		t.Fatal("unreadable release channel accepted pinned source update")
	}
}

func TestUpdateTargetRef_RejectsMalformedSHA(t *testing.T) {
	for _, bad := range []string{"abc", strings.Repeat("g", 40), strings.Repeat("a", 39), strings.Repeat("a", 41)} {
		if _, _, err := updateTargetRef("development", nil, bad); err == nil {
			t.Errorf("malformed SHA %q was accepted", bad)
		}
	}
}
