package commands

import (
	"strings"
	"testing"
)

// GH #746: a systemd-run --property flag placed AFTER /usr/local/bin/yakoupanel is
// handed to `yakoupanel migrate import` and dies with "unknown flag: --property",
// which broke every auto-create import (the only path that sets it). The
// EnvironmentFile property must sit before the command.
func TestImportSystemdRunArgs_PropertyBeforeCommand_GH746(t *testing.T) {
	args := importSystemdRunArgs(
		"01KYNJ4TMHTYQH133SKARBZ4R2", "demolab",
		[]string{"--property=EnvironmentFile=/run/yakoupanel-migrate-x.env"},
		[]string{"--target-email=a@b.test"},
	)

	idxProp, idxYakouPanel := -1, -1
	for i, a := range args {
		switch a {
		case "--property=EnvironmentFile=/run/yakoupanel-migrate-x.env":
			idxProp = i
		case "/usr/local/bin/yakoupanel":
			idxYakouPanel = i
		}
	}
	if idxProp == -1 {
		t.Fatalf("--property not present in args: %v", args)
	}
	if idxYakouPanel == -1 {
		t.Fatalf("yakoupanel binary not present in args: %v", args)
	}
	if idxProp > idxYakouPanel {
		t.Errorf("--property (idx %d) must come BEFORE /usr/local/bin/yakoupanel (idx %d); args=%v",
			idxProp, idxYakouPanel, args)
	}
}

func TestImportSystemdRunArgs_NoPropertyWhenNoPassword_GH746(t *testing.T) {
	args := importSystemdRunArgs("01KYNJ4TMHTYQH133SKARBZ4R2", "demolab", nil, nil)
	// GH746's actual invariant: every --property precedes the command —
	// one placed after /usr/local/bin/yakoupanel lands in yakoupanel's argv and
	// dies with "unknown flag". (Since JAB-242 the baseline resource
	// props are ALWAYS present, so "zero properties" is no longer the
	// no-password shape.)
	cmdAt := -1
	for i, a := range args {
		if a == "/usr/local/bin/yakoupanel" {
			cmdAt = i
			break
		}
	}
	if cmdAt < 0 {
		t.Fatalf("command not found in args=%v", args)
	}
	for _, a := range args[cmdAt:] {
		if strings.HasPrefix(a, "--property") {
			t.Errorf("--property after the command lands in yakoupanel argv (GH746); args=%v", args)
		}
	}
	// JAB-242: baseline resource controls are always present, before the command.
	joined := strings.Join(args[:cmdAt], " ")
	for _, want := range []string{"MemoryMax=", "TasksMax=", "CPUWeight=", "IOWeight="} {
		if !strings.Contains(joined, want) {
			t.Errorf("missing resource prop %s before command; args=%v", want, args)
		}
	}
	// The command tail is still well-formed.
	joined = strings.Join(args, " ")
	if !strings.Contains(joined, "/usr/local/bin/yakoupanel migrate import --job-id=01KYNJ4TMHTYQH133SKARBZ4R2 --target-user=demolab") {
		t.Errorf("malformed import command: %v", args)
	}
}
